"""
Single-case RAGAs + DeepEval scoring - the on-demand counterpart to run_eval.py.

run_eval.py scores a whole batch of results.json rows at once and is written
as a script (argparse, sys.exit on missing files) - it can't be imported
safely. This module scores exactly one row synchronously, for the frontend's
"Run Evaluation" tab: call an API (or supply an answer manually) and get
scores back immediately, the same metrics/thresholds run_eval.py uses.
"""

from __future__ import annotations

import os
from typing import Any

import app_config
from qa.eval_metrics import (
    PROJECT_METRIC_NAMES,
    build_ragas_dataset_dict,
    is_finite_score,
    run_deepeval_scores,
    select_deepeval_metric_names,
    select_ragas_metrics,
)

PASS_THRESHOLD = 0.70  # mirrors qa/run_eval.py - keep these two in sync


def build_ragas_eval_kwargs(judge_provider: str) -> dict[str, Any]:
    """
    Judge LLM + embeddings wiring for ragas.evaluate(), one per JUDGE_PROVIDER.
    Mirrors the provider branches in qa/run_eval.py STEP 5 exactly, so a single
    live-eval case is scored the same way the batch pipeline scores it.
    """
    from llm import config as llm_config

    if judge_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        from ragas.llms import LangchainLLMWrapper

        judge_llm = ChatGoogleGenerativeAI(
            model=llm_config.GEMINI_MODEL,
            google_api_key=llm_config.GEMINI_API_KEY,
            temperature=0.2,
        )
        kwargs: dict[str, Any] = {"llm": LangchainLLMWrapper(judge_llm)}
        try:
            from google import genai as google_genai
            from ragas.embeddings import GoogleEmbeddings

            kwargs["embeddings"] = GoogleEmbeddings(
                client=google_genai.Client(api_key=llm_config.GEMINI_API_KEY),
                model="gemini-embedding-001",
            )
        except ImportError:
            pass
        return kwargs

    if judge_provider == "openrouter":
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings as LCOpenAIEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper

        # ragas/instructor still read OPENAI_API_KEY for some code paths even
        # with a custom llm - route them at OpenRouter so a placeholder
        # OPENAI_API_KEY in .env doesn't cause 401s on platform.openai.com.
        or_base = llm_config.OPENROUTER_BASE_URL.rstrip("/")
        os.environ["OPENAI_API_KEY"] = llm_config.OPENROUTER_API_KEY
        os.environ["OPENAI_BASE_URL"] = or_base
        os.environ["OPENAI_API_BASE"] = or_base

        judge_llm = ChatOpenAI(
            model=llm_config.OPENROUTER_MODEL,
            openai_api_key=llm_config.OPENROUTER_API_KEY,
            openai_api_base=or_base,
            temperature=0.2,
        )
        lc_emb = LCOpenAIEmbeddings(
            model=llm_config.OPENROUTER_EMBEDDING_MODEL,
            openai_api_key=llm_config.OPENROUTER_API_KEY,
            openai_api_base=or_base,
        )
        return {
            "llm": LangchainLLMWrapper(judge_llm),
            "embeddings": LangchainEmbeddingsWrapper(lc_emb),
        }

    # openai (default)
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings as LCOpenAIEmbeddings
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    judge_llm = ChatOpenAI(
        model=llm_config.OPENAI_MODEL,
        openai_api_key=llm_config.OPENAI_API_KEY,
        temperature=0.2,
        max_tokens=int(app_config.get("openai_judge_max_tokens", 8192)),
    )
    lc_emb = LCOpenAIEmbeddings(
        model=app_config.get("openai_embedding_model", "text-embedding-3-small"),
        openai_api_key=llm_config.OPENAI_API_KEY,
    )
    return {
        "llm": LangchainLLMWrapper(judge_llm),
        "embeddings": LangchainEmbeddingsWrapper(lc_emb),
    }


def run_single_case_eval(row: dict) -> dict[str, Any]:
    """
    Score one row (question/answer/contexts/ground_truth) with the same
    RAGAs + DeepEval metrics run_eval.py uses for the batch pipeline.

    Returns {"scores": {metric_name: float|None, ...}, "errors": [str, ...]}.
    Never raises - a judge-API failure degrades to None scores plus an error
    message, matching how run_eval.py tolerates per-metric failures.
    """
    from llm import config as llm_config

    judge_provider = llm_config.JUDGE_PROVIDER
    rows = [row]
    scores: dict[str, float | None] = {name: None for name in PROJECT_METRIC_NAMES}
    errors: list[str] = []

    try:
        from datasets import Dataset
        from ragas import evaluate as ragas_evaluate

        ragas_metrics, ragas_names = select_ragas_metrics(rows)
        dataset = Dataset.from_dict(build_ragas_dataset_dict(rows))
        eval_kwargs = build_ragas_eval_kwargs(judge_provider)
        result = ragas_evaluate(dataset=dataset, metrics=ragas_metrics, **eval_kwargs)
        df = result.to_pandas()
        for name in ragas_names:
            if name in df.columns:
                val = df[name].iloc[0]
                scores[name] = float(val) if is_finite_score(val) else None
    except Exception as exc:  # noqa: BLE001 - degrade gracefully, never 500 the request
        errors.append(f"RAGAs scoring failed: {exc}")

    try:
        deepeval_names = select_deepeval_metric_names(rows)
        deepeval_rows = run_deepeval_scores(
            rows,
            judge_provider=judge_provider,
            threshold=PASS_THRESHOLD,
            metric_names=deepeval_names,
        )
        if deepeval_rows:
            scores.update(deepeval_rows[0])
    except Exception as exc:  # noqa: BLE001
        errors.append(f"DeepEval scoring failed: {exc}")

    return {"scores": scores, "errors": errors}
