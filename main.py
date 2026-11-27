"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  main.py - The YourAI RAGAs API Server                                      ║
║                                                                              ║
║  WHAT THIS FILE IS:                                                          ║
║  This is the SERVER. It runs on a machine and waits for the QA team's       ║
║  scripts to send it questions. When a question arrives, it forwards it to   ║
║  OpenAI and sends the answer back.                                           ║
║                                                                              ║
║  Think of it like a POST OFFICE:                                             ║
║    QA script → sends a letter (question) to this server                     ║
║    This server → opens the letter, forwards it to OpenAI                    ║
║    OpenAI → writes a reply (answer)                                          ║
║    This server → puts the reply in an envelope and sends it back            ║
║                                                                              ║
║  WHO RUNS THIS:                                                              ║
║  The development team. The QA team never touches this file.                  ║
║                                                                              ║
║  HOW TO START IT:                                                            ║
║    uv run uvicorn main:app --host 127.0.0.1 --port 8001                     ║
║                                                                              ║
║  TWO ENDPOINTS (URLs this server listens on):                               ║
║    GET  /health    → just checks if the server is running (like a ping)     ║
║    POST /v1/query  → the real endpoint - receives a question, returns answer ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

# ── IMPORTS ───────────────────────────────────────────────────────────────────
# Python libraries we need. Each one is a toolbox someone else built.

import ast
import csv
import json
import logging   # lets us print timestamped messages to the terminal
import os        # lets us read environment variables (from .env file)
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
# python-dotenv reads the .env file and makes its values available via os.environ
# Without this, we'd have to hardcode secrets directly in the code - very bad practice

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
# FastAPI is the web framework - it handles all the HTTP plumbing for us
# Depends = "run this function before running the route" (used for auth)
# HTTPException = how we send error responses (401, 403, 500, etc.)
# status = HTTP status code constants (status.HTTP_401_UNAUTHORIZED = 401)

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
# HTTPBearer = tells FastAPI to look for "Authorization: Bearer <token>" in headers
# HTTPAuthorizationCredentials = the object that holds the token once extracted

from pydantic import BaseModel
# Pydantic validates data shapes. If the QA team sends a request without a
# 'question' field, Pydantic catches it and returns a clear error automatically.


# ── STEP 0: LOAD SECRETS ─────────────────────────────────────────────────────
#
# load_dotenv() reads the .env file line by line and puts each value into
# the process's environment variables - like putting sticky notes in memory.
#
# IMPORTANT: This must happen BEFORE we read API keys from the environment below.

load_dotenv()

from llm import config as llm_config
from llm.env_validate import (
    is_gemini_placeholder,
    is_openai_placeholder,
    is_openrouter_placeholder,
)
from llm.router import chat, get_active_model, get_provider
from qa.live_eval import run_single_case_eval
from qa.live_store import append_live_case, delete_live_case, load_live_cases

# Set up logging so every request prints a timestamped line to the terminal.
# Format example: "2026-05-13 10:32:11  INFO  Query received: What is habeas corpus?"
# This lets the dev team watch traffic in real time.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
)
log = logging.getLogger(__name__)
# __name__ = the name of this module ("main") - helps identify which file logged the message


# ── STEP 1: READ CONFIG FROM .env ────────────────────────────────────────────
#
# os.environ["KEY"] reads a variable from the environment.
# Using ["KEY"] (square brackets) instead of .get("KEY") is intentional:
# it RAISES AN ERROR immediately if the key is missing - better to crash on
# startup than to fail silently on the first real request.

BEARER_TOKEN = os.environ["API_BEARER_TOKEN"]  # The password QA team sends with every request

# LLM_PROVIDER in .env selects openai | gemini | openrouter (see llm/router.py).
if llm_config.LLM_PROVIDER == "gemini":
    if is_gemini_placeholder(llm_config.GEMINI_API_KEY):
        sys.exit(
            "ERROR: GEMINI_API_KEY is missing or still a placeholder in .env.\n"
            "Set LLM_PROVIDER=gemini and add a real Gemini API key."
        )
elif llm_config.LLM_PROVIDER == "openrouter":
    if is_openrouter_placeholder(llm_config.OPENROUTER_API_KEY):
        sys.exit(
            "ERROR: OPENROUTER_API_KEY is missing or still a placeholder in .env.\n"
            "Set LLM_PROVIDER=openrouter and add a real OpenRouter API key."
        )
elif is_openai_placeholder(llm_config.OPENAI_API_KEY):
    sys.exit(
        "ERROR: OPENAI_API_KEY is missing or still a placeholder in .env.\n"
        "Add an OpenAI key or set LLM_PROVIDER=gemini / openrouter."
    )

log.info(
    "LLM provider: %s (model: %s)",
    llm_config.LLM_PROVIDER,
    get_active_model(),
)


# ── STEP 2: CREATE THE FASTAPI APPLICATION ───────────────────────────────────
#
# FastAPI() is the main app object. Everything else attaches to it.
# title/description/version appear in the auto-generated docs at /docs

app = FastAPI(
    title="YourAI RAGAs API",
    description="Bespoke wrapper exposing the YourAI chat agent for QA evaluation.",
    version="0.1.0",
)

# CORS: the bundled frontend (served below, same origin) doesn't need this,
# but it lets the console be opened from a different origin during local dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = Path(__file__).resolve().parent
RESULTS_PATH = BASE_DIR / "qa" / "results" / "results.json"
SCORES_PATH = BASE_DIR / "qa" / "results" / "scores.csv"
TEST_CASES_PATH = BASE_DIR / "qa" / "test_cases.json"

START_TIME = time.monotonic()  # set once at process start, used to report uptime in /health


# ── STEP 3: AUTHENTICATION ───────────────────────────────────────────────────
#
# We don't want random people calling this API - only the QA team.
# We protect it with a BEARER TOKEN - a long random password that the QA team
# includes in every request header, like:
#   Authorization: Bearer b68596d90b0ebf8ba...
#
# How it works:
#   1. bearer_scheme extracts the token from the "Authorization" header
#   2. verify_token() checks if it matches our secret token from .env
#   3. If it doesn't match → reject the request with a 401 error
#   4. If it matches → let the request through to the route handler
#
# The Depends() mechanism means FastAPI calls verify_token() AUTOMATICALLY
# before running any route that declares it as a dependency. The route handler
# never even runs if auth fails.

bearer_scheme = HTTPBearer()
# HTTPBearer tells FastAPI: "look for 'Authorization: Bearer <token>' in headers"

def verify_token(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> None:
    """
    Check the bearer token. Raise HTTP 401 if it's wrong.

    This function runs before every protected route.
    Think of it as the security guard at the front door.
    """
    if credentials.credentials != BEARER_TOKEN:
        # Log a warning so devs can see if someone is trying invalid tokens
        log.warning("Rejected request - bad token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
        )
    # If we reach here without raising, the token is valid - gate is open


# ── STEP 4: REQUEST AND RESPONSE SHAPES (PYDANTIC MODELS) ───────────────────
#
# These classes define exactly what JSON the API accepts and returns.
#
# WHY THIS MATTERS FOR QA:
# RAGAs needs four specific fields to score an answer:
#   question     - what was asked
#   answer       - what the AI said
#   contexts     - document chunks used to form the answer (empty in Tier 1)
#   ground_truth - the correct answer (QA team provides this separately)
#
# Our API returns question + answer + contexts.
# The QA team's client.py combines that with ground_truth from test_cases.json.

class QueryRequest(BaseModel):
    """
    The shape of the JSON body the QA team sends TO this API.

    Example request body:
    {
        "question": "What is habeas corpus?",
        "intent": "Legal Q&A"
    }
    """
    question: str
    # Required. If missing, FastAPI automatically returns a 422 error.

    intent: str = "General Chat"
    # Which YourAI mode is being tested.
    # Default = "General Chat" if not specified.
    # Values: "General Chat", "Legal Q&A", "Legal Research",
    #         "Case Law Analysis", "Find Document", "Clause Analysis", "Clause Comparison"

    system_prompt: str | None = None
    # Optional. Lets the QA team override the system prompt to test different
    # persona configurations without restarting the server.
    # If not provided, the default legal assistant prompt is used.


class QueryResponse(BaseModel):
    """
    The shape of the JSON body this API sends BACK to the QA team.

    Example response body:
    {
        "question": "What is habeas corpus?",
        "answer": "Habeas corpus is a legal action that...",
        "contexts": [],
        "model": "gpt-4o-mini"
    }
    """
    question: str
    # Echoed back so client.py can match the response to the right test case
    # (useful if the QA team ever parallelises calls)

    answer: str
    # The full text of the AI's response

    contexts: list[str]
    # The document chunks that were retrieved to help form the answer.
    # In Tier 1 this is always [] because we have no document retrieval yet.
    # In Tier 2 (Chroma vector store) this will contain actual legal text excerpts.
    # RAGAs uses this field for faithfulness, context_precision, context_recall metrics.

    model: str
    # Which model produced this answer - for traceability in the QA report


# ── STEP 5: ROUTE HANDLERS ───────────────────────────────────────────────────
#
# Routes are the actual endpoints - the URLs the API listens on.
# Each route is a Python function decorated with @app.get() or @app.post()

@app.get("/health")
def health():
    """
    Liveness + status check endpoint.

    PURPOSE: Before the QA team runs their full test suite, client.py calls
    this endpoint first to confirm the server is alive. If this fails,
    the script stops immediately with a clear error message instead of
    sending 75 questions and getting 75 confusing errors back.

    Also used by the bundled frontend's status pill to show more than just
    online/offline - which LLM is wired up, how long the server has been up,
    and whether a QA dataset is available for the dashboard.

    Returns: {
        "ok": true,
        "version": "0.1.0",
        "provider": "openai",
        "model": "gpt-4o-mini",
        "uptime_seconds": 42,
        "results_available": true,
        "scores_available": true
    }
    """
    return {
        "ok": True,
        "version": app.version,
        "provider": get_provider(),
        "model": get_active_model(),
        "uptime_seconds": round(time.monotonic() - START_TIME),
        "results_available": RESULTS_PATH.exists(),
        "scores_available": SCORES_PATH.exists(),
    }


@app.post(
    "/v1/query",
    response_model=QueryResponse,         # FastAPI will validate our return value against this shape
    dependencies=[Depends(verify_token)], # Auth runs FIRST - if token is bad, we never reach the function body
)
def query(body: QueryRequest) -> QueryResponse:
    """
    The main endpoint. Receives a question, sends it to OpenAI, returns the answer.

    FLOW:
      1. Auth check (automatic via Depends above)
      2. Log the incoming question
      3. Build the system prompt (the AI's "personality/role" instructions)
      4. Call OpenAI with system prompt + user question
      5. Extract the answer text
      6. Return it in the QueryResponse format

    The QA team's client.py calls this endpoint once per test case.
    """

    # Log the question so devs can monitor activity in the terminal
    # [:80] = only log first 80 characters to keep logs readable
    log.info("Query received - intent: %s | question: %s", body.intent, body.question[:80])

    # ── Build the system prompt ───────────────────────────────────────────────
    #
    # The system prompt is the instruction we give the AI BEFORE the user's question.
    # It defines the AI's role, personality, and constraints.
    # Think of it as the briefing you give a new employee on their first day.
    #
    # The QA team can override this via body.system_prompt to test whether
    # different instructions produce better or worse answers.
    # If they don't override, we use this default legal assistant prompt.

    system = body.system_prompt or (
        "You are a helpful AI legal assistant for a US law firm. "
        "Answer questions clearly and accurately. "
        "If you do not know the answer, say so - do not guess."
    )

    # ── Call configured LLM (OpenAI / Gemini / OpenRouter via llm.router) ───
    answer = chat(
        body.question,
        system_text=system,
        temperature=0.2,
    )
    log.info("Answer generated - %d characters", len(answer))

    # ── Return the response ───────────────────────────────────────────────────
    #
    # We return a QueryResponse object. FastAPI automatically serialises it to JSON.
    # The QA team's client.py reads this JSON and saves it to results.json.

    return QueryResponse(
        question=body.question,   # echo the question back
        answer=answer,            # the AI's full response text
        contexts=[],              # Tier 1: no retrieval - empty list
                                  # Tier 2: this will contain real document chunks
        model=get_active_model(),  # record which model answered
    )


# ── STEP 6: QA DASHBOARD DATA (read-only, powers the bundled frontend) ─────
#
# These two endpoints just serve the QA pipeline's already-generated output
# files (qa/results/results.json and scores.csv) as JSON, so the frontend
# can render a table/dashboard without needing filesystem access itself.
# They don't require the bearer token: they expose no secrets, just the
# QA team's own locally generated eval output.

_METRIC_FIELDS = [
    "answer_relevancy", "answer_correctness", "answer_similarity",
    "faithfulness", "context_precision", "context_recall",
    "non_advice", "hallucination", "contextual_relevancy",
]
_LIST_FIELDS = ["retrieved_contexts", "reference_contexts"]


def _parse_score_cell(value: str):
    """CSV cells are always strings; coerce metric columns to float."""
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return value


@app.get("/v1/results")
def get_results():
    """Serve qa/results/results.json (raw question/answer/contexts) for the dashboard."""
    if not RESULTS_PATH.exists():
        return []
    with RESULTS_PATH.open(encoding="utf-8") as f:
        return json.load(f)


@app.get("/v1/scores")
def get_scores():
    """Serve qa/results/scores.csv (per-case RAGAs metrics) as JSON for the dashboard."""
    if not SCORES_PATH.exists():
        return []

    rows = []
    with SCORES_PATH.open(newline="", encoding="utf-8") as f:
        for raw_row in csv.DictReader(f):
            row = dict(raw_row)
            for field in _METRIC_FIELDS:
                if field in row:
                    row[field] = _parse_score_cell(row[field])
            for field in _LIST_FIELDS:
                # These columns hold a Python list repr (e.g. "['chunk one', 'chunk two']"),
                # not JSON - ast.literal_eval decodes it; fall back to the raw string on
                # any malformed row instead of failing the whole response.
                if row.get(field):
                    try:
                        row[field] = ast.literal_eval(row[field])
                    except (ValueError, SyntaxError):
                        pass
            rows.append(row)
    return rows


# ── STEP 6b: LOAD TEST CASES + RUN-AND-SCORE A LIVE CASE ────────────────────
#
# Powers the frontend's "Run Evaluation" tab:
#   - GET  /v1/test-cases        lets it load qa/test_cases.json into a picker
#   - POST /v1/live-eval         calls an API (or takes a manual answer),
#                                 scores it with the same RAGAs + DeepEval
#                                 metrics run_eval.py uses, and saves it
#   - GET  /v1/live-cases        lists cases saved that way
#   - DELETE /v1/live-cases/{id} removes one
#
# These are intentionally NOT written into qa/results/results.json or
# scores.csv - those belong to the CLI pipeline (qa/client.py + run_eval.py)
# and get overwritten on every pipeline run. Cases from this tab live in
# their own file (qa/results/live_cases.json) so the two never collide; the
# dashboard reads both and merges them.

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful AI legal assistant for a US law firm. "
    "Answer questions clearly and accurately. "
    "If you do not know the answer, say so - do not guess."
)


def call_pwa_api(
    question: str,
    intent: str,
    pwa_base_url: str,
    pwa_login_email: str,
    pwa_login_password: str,
    pwa_otp: str,
) -> tuple[str, list[str], str]:
    """
    Ask a question through a cookie-authenticated site (login -> start a chat ->
    send the message), using credentials supplied with this one request rather
    than the server's own .env. Backs the Settings panel's "Login (site account)"
    mode so each person can point this at their own target site/account without
    editing files on the server. Nothing here is written to this server's .env;
    the target site's own session cookies may be cached locally (qa/.pwa_auth.json)
    exactly as the CLI pipeline already does.
    """
    import requests

    from yourai_chat.exceptions import YourAIAuthError, YourAINetworkError, YourAIResponseError
    from yourai_pwa.auth import login_with_credentials
    from yourai_pwa.client import YourAIPWAClient
    from yourai_pwa.config import build_pwa_config

    try:
        pwa_config = build_pwa_config(
            base_url=pwa_base_url,
            login_email=pwa_login_email,
            login_password=pwa_login_password,
            login_otp=pwa_otp,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    try:
        # auto_login=False + an explicit login here (instead of letting the client's
        # usual ensure_authenticated() run) because that path reads qa/.pwa_auth.json,
        # a cache file shared across every request to this server. Skipping it means
        # this call always authenticates with exactly the credentials just submitted,
        # never a different user's (or the CLI's) previously cached session.
        client = YourAIPWAClient(pwa_config, auto_login=False)
        login_with_credentials(client._session, pwa_config)
        intents = client.get_intents()
        wanted = (intent or "").strip().lower()
        intent_id = next(
            (item.get("id") for item in intents if (item.get("name") or "").strip().lower() == wanted),
            None,
        ) or (intents[0].get("id") if intents else None)
        if not intent_id:
            raise HTTPException(status_code=502, detail="Target site returned no chat intents to use.")

        conversation_id = client.start_conversation(reuse=False)
        reply = client.chat(
            conversation_id=conversation_id,
            message=question,
            intent_id=intent_id,
            retrieval_mode=pwa_config.default_retrieval_mode,
        )
    except HTTPException:
        raise
    except YourAIAuthError as exc:
        raise HTTPException(status_code=401, detail=f"Target site rejected the login: {exc}")
    except (YourAIResponseError, YourAINetworkError) as exc:
        raise HTTPException(status_code=502, detail=f"Target site error: {exc}")
    except requests.exceptions.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach {pwa_config.base_url}: {exc}")

    answer = str(reply.get("answer") or "").strip()
    return answer, [], f"pwa:{pwa_config.base_url}"


def call_configured_api(
    question: str,
    intent: str,
    system_prompt: str | None,
    api_url: str | None,
    api_token: str | None,
    backend_mode: str = "direct",
    pwa_base_url: str | None = None,
    pwa_login_email: str | None = None,
    pwa_login_password: str | None = None,
    pwa_otp: str | None = None,
) -> tuple[str, list[str], str]:
    """
    Get an answer for `question`, either by calling an external API server-side
    (so the browser never has to make a cross-origin request itself and never
    needs that API's CORS policy to cooperate) or, when api_url is blank, by
    calling this server's own answer logic in-process.

    Used by both POST /v1/call-api (the API Tester tab) and POST /v1/live-eval
    (the Run Evaluation tab's "Call an API" mode) - one real implementation,
    not two copies that could drift apart.

    Returns (answer, contexts, model_used). Raises HTTPException on failure.
    """
    if backend_mode == "pwa":
        return call_pwa_api(
            question,
            intent,
            pwa_base_url or "",
            pwa_login_email or "",
            pwa_login_password or "",
            pwa_otp or "",
        )

    target_url = (api_url or "").strip()
    if target_url and not target_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="api_url must start with http:// or https://")

    if not target_url:
        # No api_url given: the target is this server's own /v1/query. Check the
        # bearer token exactly as verify_token() does for a real call to that
        # endpoint - this must stay a real auth check, not a trusted shortcut,
        # or the API Tester would stop actually testing the API it claims to call.
        if api_token != BEARER_TOKEN:
            raise HTTPException(status_code=401, detail="Invalid or missing bearer token.")
        system = system_prompt or DEFAULT_SYSTEM_PROMPT
        answer = chat(question, system_text=system, temperature=0.2).strip()
        contexts: list[str] = []
        model_used = get_active_model()
    else:
        try:
            headers = {"Content-Type": "application/json"}
            if api_token:
                headers["Authorization"] = f"Bearer {api_token}"
            payload = {"question": question, "intent": intent}
            if system_prompt:
                payload["system_prompt"] = system_prompt

            resp = requests.post(target_url, json=payload, headers=headers, timeout=60)
            if resp.status_code in (401, 403):
                raise HTTPException(
                    status_code=502,
                    detail=f"Target API rejected the bearer token ({resp.status_code}).",
                )
            resp.raise_for_status()
            data = resp.json()
            answer = str(data.get("answer") or "").strip()
            contexts = [c for c in (data.get("contexts") or []) if isinstance(c, str) and c.strip()]
            model_used = str(data.get("model") or target_url)
        except HTTPException:
            raise
        except requests.exceptions.Timeout:
            raise HTTPException(status_code=504, detail=f"Timed out calling {target_url}.")
        except requests.exceptions.RequestException as exc:
            raise HTTPException(status_code=502, detail=f"Could not reach {target_url}: {exc}")

    if not answer:
        raise HTTPException(status_code=502, detail="The target API returned an empty answer.")

    return answer, contexts, model_used


class CallApiRequest(BaseModel):
    """
    Body for POST /v1/call-api - the API Tester tab's own endpoint.

    This exists so the Tester tab can point at *any* API (not just this
    server's own /v1/query) without hitting the browser's CORS restrictions:
    the browser calls this server, this server calls the target, and reflects
    the answer back. Leave api_url blank to call this server's own /v1/query
    logic in-process instead.
    """
    question: str
    intent: str = "General Chat"
    system_prompt: str | None = None
    api_url: str | None = None
    api_token: str | None = None
    backend_mode: str = "direct"    # "direct" | "pwa" - see Settings panel
    pwa_base_url: str | None = None
    pwa_login_email: str | None = None
    pwa_login_password: str | None = None
    pwa_otp: str | None = None


@app.post("/v1/call-api")
def call_api(body: CallApiRequest):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question is required.")

    answer, contexts, model_used = call_configured_api(
        question=question,
        intent=body.intent,
        system_prompt=body.system_prompt,
        api_url=body.api_url,
        api_token=body.api_token,
        backend_mode=body.backend_mode,
        pwa_base_url=body.pwa_base_url,
        pwa_login_email=body.pwa_login_email,
        pwa_login_password=body.pwa_login_password,
        pwa_otp=body.pwa_otp,
    )
    return {"question": question, "answer": answer, "contexts": contexts, "model": model_used}


@app.get("/v1/test-cases")
def get_test_cases():
    """Serve qa/test_cases.json so the Run Evaluation tab can load/pick a case."""
    if not TEST_CASES_PATH.exists():
        return []
    with TEST_CASES_PATH.open(encoding="utf-8") as f:
        return json.load(f)


class TestCasesUpload(BaseModel):
    cases: list[dict]


@app.post("/v1/test-cases")
def upload_test_cases(body: TestCasesUpload):
    """
    Replace qa/test_cases.json with an uploaded file, from the Run Evaluation
    tab's upload control. This is the real file qa/client.py, generate_cases.py
    and run_eval.py all read, so the existing file is backed up first (as
    qa/test_cases.backup-<timestamp>.json) rather than just overwritten.
    """
    cases = body.cases
    if not cases:
        raise HTTPException(status_code=422, detail="Upload must contain at least one test case.")

    seen_ids: set[str] = set()
    for index, case in enumerate(cases):
        case_id = case.get("id") if isinstance(case, dict) else None
        question = case.get("question") if isinstance(case, dict) else None
        if not case_id or not str(case_id).strip():
            raise HTTPException(status_code=422, detail=f"Case at index {index} is missing an 'id'.")
        if not question or not str(question).strip():
            raise HTTPException(status_code=422, detail=f"Case {case_id!r} is missing a 'question'.")
        if case_id in seen_ids:
            raise HTTPException(status_code=422, detail=f"Duplicate case id {case_id!r} in the uploaded file.")
        seen_ids.add(case_id)

    if TEST_CASES_PATH.exists():
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = TEST_CASES_PATH.parent / f"{TEST_CASES_PATH.stem}.backup-{timestamp}.json"
        backup_path.write_text(TEST_CASES_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    TEST_CASES_PATH.write_text(json.dumps(cases, indent=2), encoding="utf-8")
    return {"saved": len(cases)}


@app.get("/v1/live-cases")
def get_live_cases():
    """Serve cases added through the Run Evaluation tab (API-called or manual)."""
    return load_live_cases()


@app.delete("/v1/live-cases/{case_id}")
def remove_live_case(case_id: str):
    if not delete_live_case(case_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No live case with id {case_id!r}.",
        )
    return {"deleted": case_id}


class LiveEvalRequest(BaseModel):
    """
    Body for POST /v1/live-eval.

    mode="api": call api_url (defaults to this server's own /v1/query) to get
    an answer, then score it. The target must return JSON shaped like
    QueryResponse above: an "answer" string, optionally a "contexts" list.

    mode="manual": `answer` is used as-is - no API call. Useful for scoring a
    question/answer/ground-truth triple you already have.
    """
    question: str
    ground_truth: str
    mode: str = "api"  # "api" | "manual"
    intent: str = "General Chat"
    system_prompt: str | None = None
    api_url: str | None = None
    api_token: str | None = None
    backend_mode: str = "direct"    # "direct" | "pwa" - see Settings panel
    pwa_base_url: str | None = None
    pwa_login_email: str | None = None
    pwa_login_password: str | None = None
    pwa_otp: str | None = None
    answer: str | None = None       # required when mode="manual"
    contexts: list[str] = []        # manual mode only; API mode gets contexts from the response


@app.post("/v1/live-eval")
def live_eval(body: LiveEvalRequest):
    question = body.question.strip()
    ground_truth = body.ground_truth.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question is required.")
    if not ground_truth:
        raise HTTPException(status_code=422, detail="ground_truth is required.")

    if body.mode == "manual":
        answer = (body.answer or "").strip()
        if not answer:
            raise HTTPException(status_code=422, detail="answer is required in manual mode.")
        contexts = [c.strip() for c in body.contexts if isinstance(c, str) and c.strip()]
        model_used = "manual"

    elif body.mode == "api":
        answer, contexts, model_used = call_configured_api(
            question=question,
            intent=body.intent,
            system_prompt=body.system_prompt,
            api_url=body.api_url,
            api_token=body.api_token,
            backend_mode=body.backend_mode,
            pwa_base_url=body.pwa_base_url,
            pwa_login_email=body.pwa_login_email,
            pwa_login_password=body.pwa_login_password,
            pwa_otp=body.pwa_otp,
        )
    else:
        raise HTTPException(status_code=422, detail="mode must be 'api' or 'manual'.")

    # Score it (same RAGAs + DeepEval metrics run_eval.py uses) - this is the
    # slow step (judge LLM calls), expect several seconds to ~a minute.
    eval_result = run_single_case_eval(
        {"question": question, "answer": answer, "ground_truth": ground_truth, "contexts": contexts}
    )

    case_id = f"LIVE-{uuid.uuid4().hex[:8]}"
    append_live_case({
        "id": case_id,
        "question": question,
        "answer": answer,
        "reference": ground_truth,
        "retrieved_contexts": contexts,
        "intent": body.intent,
        "case_type": "live",
        "source": "manual" if body.mode == "manual" else "live_api",
        "model": model_used,
        "created_at": datetime.now(timezone.utc).isoformat(),
        **eval_result["scores"],
    })

    return {
        "id": case_id,
        "answer": answer,
        "model": model_used,
        "contexts": contexts,
        "scores": eval_result["scores"],
        "errors": eval_result["errors"],
    }


# ── STEP 7: SERVE THE FRONTEND ───────────────────────────────────────────
#
# Mounted last and at "/" so it only catches requests that didn't match one
# of the explicit routes above (FastAPI/Starlette matches routes in the
# order they were added, and the mount is added after everything else).
app.mount("/", StaticFiles(directory=BASE_DIR / "frontend", html=True), name="frontend")
