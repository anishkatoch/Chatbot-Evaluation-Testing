"""Read LLM settings from config.yaml (provider/model choice) and .env (secrets)."""

import os

import app_config

# openai | gemini | openrouter - single switch for generate_cases, main.py, and default judge
LLM_PROVIDER = str(app_config.get("llm_provider", "openai")).strip().lower()

# OpenAI / ChatGPT
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = str(app_config.get("openai_model", "gpt-4o-mini"))

# Google Gemini (REST API - same as Google AI Studio curl examples)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = str(app_config.get("gemini_model", "gemini-2.5-flash"))
GEMINI_API_BASE = str(
    app_config.get("gemini_api_base", "https://generativelanguage.googleapis.com/v1beta")
)

# OpenRouter (OpenAI-compatible API - good when Gemini quota is exhausted)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = str(app_config.get("openrouter_model", "openai/gpt-4o-mini"))
# RAGAs answer_similarity uses embeddings; must route through OpenRouter when judging there.
OPENROUTER_EMBEDDING_MODEL = str(
    app_config.get("openrouter_embedding_model", "openai/text-embedding-3-small")
)
OPENROUTER_BASE_URL = str(app_config.get("openrouter_base_url", "https://openrouter.ai/api/v1"))
# OpenRouter bills against max_tokens; keep low for judge/JSON tasks (default SDK ≈ 16384).
OPENROUTER_MAX_TOKENS = int(app_config.get("openrouter_max_tokens", 4096))

# Optional: separate provider for RAGAs + DeepEval judge in run_eval.py (defaults to LLM_PROVIDER)
JUDGE_PROVIDER = str(app_config.get("judge_provider", LLM_PROVIDER)).strip().lower()
