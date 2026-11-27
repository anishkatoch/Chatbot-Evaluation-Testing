# YourAI RAGAs API

A FastAPI server and QA evaluation pipeline for testing the quality of **YourAI**, a legal AI assistant for US law firms. It scores YourAI's answers using [RAGAs](https://github.com/explodinggradients/ragas) and [DeepEval](https://github.com/confident-ai/deepeval) metrics, so the team can measure answer quality objectively instead of eyeballing transcripts.

The repo has three pieces that work together:

1. **`main.py`** - a small FastAPI server that wraps an LLM (OpenAI, Gemini, or OpenRouter) behind a bearer-token-protected `/v1/query` endpoint, standing in for the real YourAI API during local testing.
2. **`qa/`** - the evaluation pipeline: turn an Excel sheet of questions into scored test cases against a real or mock YourAI backend.
3. **`frontend/`** - a bundled single-page web console (served by `main.py` at `/`) with three tabs: **Ask a Question** (API tester), **Check an Answer** (run a single live evaluation), and **Test Results** (dashboard over the pipeline's output).

---

## Table of contents

- [How it fits together](#how-it-fits-together)
- [Quick start](#quick-start)
- [Configuration (`.env`)](#configuration-env)
- [Running the mock API server](#running-the-mock-api-server)
- [The QA pipeline](#the-qa-pipeline)
- [The web console](#the-web-console)
- [RAGAs / DeepEval metrics](#ragas--deepeval-metrics)
- [Project layout](#project-layout)
- [Running tests](#running-tests)
- [Troubleshooting](#troubleshooting)

---

## How it fits together

```
test_cases.xlsx (or .docx)
        |  qa/ingest_cases.py
        v
qa/test_cases.json  <-------------------+
        |  qa/generate_cases.py         |  (optional: AI fills ground_truth
        v                               |   + generates more cases)
qa/test_cases.json (enriched)  ---------+
        |  qa/client.py  (calls the API: mock | yourai | pwa backend)
        v
qa/results/results.json
        |  qa/run_eval.py  (RAGAs + DeepEval judge an LLM scores every case)
        v
qa/results/scores.csv + qa/results/report.html
```

The API backend is selected per run with `API_BACKEND` in `.env` (or `--backend` on the CLI):

| Backend | What it calls | When to use it |
|---|---|---|
| `mock` | `main.py`, run locally on `127.0.0.1:8001` | Local development, testing the pipeline itself |
| `yourai` | YourAI's dev machine-to-machine Chat API | Evaluating a real YourAI deployment |
| `pwa` | The YourAI QA web app (cookie-based login) | Evaluating through the same UI a user would use |

---

## Quick start

Requires **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`.

```bash
# 1. Clone and enter the project
git clone https://github.com/anishkatoch/Chatbot-Evaluation-Testing.git
cd Chatbot-Evaluation-Testing

# 2. Install dependencies
uv sync
# or: pip install -e .

# 3. Create your local .env from the template
cp .env.example .env
# then edit .env and fill in the keys you need (see below)

# 4. Start the mock API server + web console
uv run uvicorn main:app --host 127.0.0.1 --port 8001
# open http://127.0.0.1:8001 in a browser for the console
```

With the server running and `API_BACKEND=mock` in `.env`, you can run the full pipeline end to end:

```bash
cd qa
python ingest_cases.py --file ../documents/TestCases.xlsx   # Excel -> test_cases.json
python generate_cases.py                                     # fill ground truth + generate more cases
python client.py --backend mock                              # collect answers -> results.json
python run_eval.py                                            # score -> scores.csv + report.html
```

Open `qa/results/report.html` in a browser for the final report.

---

## Configuration (`.env`)

**Never commit `.env`** - it holds real API keys and credentials. The repo ships a fully documented `.env.example`; copy it and fill in only what the backend/provider you're using actually needs:

```bash
cp .env.example .env
```

Key groups in `.env.example`:

| Section | Purpose |
|---|---|
| `API_BACKEND` | Picks the collector: `mock`, `yourai`, or `pwa` |
| `API_BEARER_TOKEN`, `MOCK_API_URL` | Used by `main.py` and the `mock` backend |
| `YOURAI_PWA_*` | Login + session config for the `pwa` backend (QA web app) |
| `YOURAI_*` | Client ID/secret + IDs for the `yourai` M2M Chat API backend |
| `LLM_PROVIDER` + `OPENAI_API_KEY` / `GEMINI_API_KEY` / `OPENROUTER_API_KEY` | Which LLM powers `main.py`'s mock answers and `generate_cases.py` |
| `JUDGE_PROVIDER` | Optional separate LLM used as the RAGAs/DeepEval judge in `run_eval.py` (defaults to `LLM_PROVIDER`) |

See the comments in [`.env.example`](.env.example) for every variable, defaults, and where to get each key.

---

## Running the mock API server

`main.py` is a stand-in for a real YourAI deployment: a single `/v1/query` endpoint protected by a bearer token, backed by whichever LLM provider is configured.

```bash
uv run uvicorn main:app --host 127.0.0.1 --port 8001
```

- `GET /health` - liveness + status (provider, model, uptime, whether result/score files exist)
- `POST /v1/query` - the main endpoint, requires `Authorization: Bearer <API_BEARER_TOKEN>`
- `GET /v1/results`, `GET /v1/scores`, `GET /v1/test-cases`, `GET /v1/live-cases` - read-only endpoints that feed the bundled web console
- `POST /v1/call-api`, `POST /v1/live-eval` - power the console's "Ask a Question" and "Check an Answer" tabs
- `/` - serves the bundled `frontend/` console

---

## The QA pipeline

All pipeline scripts live in `qa/` and are run from there unless noted.

### 1. Write test questions

Create an Excel file (or `.docx`) with columns `question`, `case_type`, `intent`, and optionally `document_file` (see [`documents/README.md`](documents/README.md) for grounding questions in a real document). Four case types are used throughout: `positive`, `negative`, `edge`, `adversarial`, across YourAI's seven intents (General Chat, Legal Q&A, Legal Research, Case Law Analysis, Find Document, Clause Analysis, Clause Comparison).

### 2. Import it

```bash
python ingest_cases.py --file TestCases.xlsx
python ingest_cases.py --file new_cases.xlsx --merge   # add without replacing existing cases
```

Produces/updates `qa/test_cases.json`.

### 3. Generate ground truth (optional)

```bash
python generate_cases.py --from-session --refill-ground-truth --types positive --count 3
```

Uses the configured LLM to fill empty `ground_truth` fields and optionally generate additional cases per type. See `python generate_cases.py --help` for the full set of flags (`--from-test-cases`, `--load-all-documents`, `--fill-ground-truth-only`, `--skip-fill`, etc).

### 4. Collect answers

```bash
python client.py --backend mock      # against main.py on MOCK_API_URL
python client.py --backend yourai    # against the real YourAI M2M API
python client.py --backend pwa       # against the YourAI QA web app
```

Saves every question/answer pair to `qa/results/results.json`. For the `pwa` backend, run `python bootstrap_session.py --document documents/CaseFile.docx` first to log in, open a chat, upload the document, and fetch intents into `qa/session.json`.

### 5. Score and report

```bash
python run_eval.py
```

Scores every case with RAGAs and DeepEval using the judge LLM, producing `qa/results/scores.csv` (per-case metrics) and `qa/results/report.html` (a readable report broken down by intent and case type, with pass/fail thresholds).

A non-technical walkthrough of this same flow, written for a QA team with no coding background, is in [`qa/QA_GUIDE.md`](qa/QA_GUIDE.md).

---

## The web console

`frontend/` is a vanilla HTML/CSS/JS single-page app served by `main.py` at `/`. Three tabs:

- **Ask a Question** - send a single question to any API (this server's own `/v1/query`, or a different URL) and see the raw answer, useful for manually poking at a backend.
- **Check an Answer** - run one question through an API (or type an answer manually) and score it immediately with the same RAGAs/DeepEval metrics `run_eval.py` uses, without running the full pipeline. Saved to `qa/results/live_cases.json`, separate from the CLI pipeline's output so the two never overwrite each other.
- **Test Results** - a dashboard over `qa/results/results.json` and `qa/results/scores.csv`, plus a status pill showing which LLM provider/model is active, server uptime, and whether result/score files exist.

---

## RAGAs / DeepEval metrics

| Metric | Active today? | Question it answers |
|---|---|---|
| Answer Relevancy | Yes | Did the AI answer the actual question? |
| Answer Correctness | Yes | How accurate is the answer vs. the ground truth? |
| Answer Similarity | Yes | Does the answer mean the same thing as the ground truth? |
| Faithfulness | Needs retrieval context | Is the answer grounded in the retrieved documents, or hallucinated? |
| Context Precision | Needs retrieval context | Were the retrieved documents actually relevant? |
| Context Recall | Needs retrieval context | Did retrieval surface everything needed to answer fully? |

All scores are 0-1. `report.html` treats 0.70+ as passing and flags anything lower, plus a specific warning if `negative` (should-refuse) cases score unexpectedly high, which usually means the assistant is engaging with a request it should have declined.

---

## Project layout

```
main.py                   FastAPI server (mock API + console host)
llm/                       LLM provider router (openai | gemini | openrouter)
frontend/                  Bundled web console (static HTML/CSS/JS)
qa/                         Evaluation pipeline scripts
  ingest_cases.py           Excel/docx -> test_cases.json
  generate_cases.py         AI-generated ground truth + extra cases
  client.py                 Collects answers (mock | yourai | pwa backends)
  collectors/               One collector implementation per backend
  run_eval.py                RAGAs + DeepEval scoring -> scores.csv + report.html
  bootstrap_session.py       Logs into the PWA backend, opens a chat, uploads a document
  eval_metrics.py             Metric definitions used by run_eval.py
  live_eval.py / live_store.py  Powers the console's "Check an Answer" tab
  QA_GUIDE.md                 Non-technical pipeline walkthrough for a QA team
documents/                  Local document fixtures for corpus-grounded test cases (gitignored; see documents/README.md)
yourai_pwa/                 Client for the YourAI QA web app (PWA) backend
yourai_chat/                Client for the YourAI M2M Chat API backend
validators/                 Rule-based response validators (used alongside RAGAs scores)
tests/                      Unit tests (pytest)
```

---

## Running tests

```bash
uv run pytest
# or: pytest
```

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Server exits immediately with a message about a placeholder API key | `LLM_PROVIDER` in `.env` doesn't match the key you filled in (or the key is still the placeholder text) |
| `401 Unauthorized` calling `/v1/query` | `API_BEARER_TOKEN` in the request doesn't match `.env` |
| `Cannot reach the API` from `client.py` | The target server isn't running, or `MOCK_API_URL` / the backend URL is wrong |
| `run_eval.py` is slow | Expected - it calls the judge LLM once per case per metric; use `RUN_EVAL_MAX_CASES` in `.env` to score a subset while iterating |
| OpenRouter returns `402` | Account credits are low; lower `OPENROUTER_MAX_TOKENS` in `.env` |

---

## License

Internal project - no license file included.
