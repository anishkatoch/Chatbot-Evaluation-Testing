"""Chat API (client-credentials / M2M) configuration from environment variables."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
import app_config


@dataclass(frozen=True)
class ChatAPIConfig:
    base_url: str
    client_id: str
    client_secret: str
    org_id: str
    user_id: str
    default_conversation_id: str
    default_retrieval_mode: str
    timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float

    @property
    def chat_url(self) -> str:
        base = self.base_url.rstrip("/")
        return f"{base}/api/v1/chat/respond"


def load_config() -> ChatAPIConfig:
    """Load chat API credentials from .env and settings from config.yaml."""
    client_id = os.getenv("CHAT_API_CLIENT_ID", "")
    client_secret = os.getenv("CHAT_API_CLIENT_SECRET", "")
    missing = [
        key
        for key, val in {
            "CHAT_API_CLIENT_ID": client_id,
            "CHAT_API_CLIENT_SECRET": client_secret,
        }.items()
        if not val
    ]
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}"
        )
    if client_id.startswith("YOUR_") or client_secret.startswith("YOUR_"):
        raise RuntimeError(
            "CHAT_API_CLIENT_ID / CHAT_API_CLIENT_SECRET are still placeholders in .env. "
            "Use dev-client-id and dev-client-secret (see .env.example / API brief)."
        )

    base_url = str(app_config.get("chat_api_base_url", "")).strip()
    org_id = str(app_config.get("chat_api_org_id", "")).strip()
    user_id = str(app_config.get("chat_api_user_id", "")).strip()
    missing_config = [
        key
        for key, val in {
            "chat_api_base_url": base_url,
            "chat_api_org_id": org_id,
            "chat_api_user_id": user_id,
        }.items()
        if not val
    ]
    if missing_config:
        raise RuntimeError(
            f"Missing required config.yaml settings: {', '.join(missing_config)}"
        )

    return ChatAPIConfig(
        base_url=base_url,
        client_id=client_id,
        client_secret=client_secret,
        org_id=org_id,
        user_id=user_id,
        default_conversation_id=str(app_config.get("chat_api_conversation_id", "")).strip(),
        default_retrieval_mode=str(app_config.get("default_retrieval_mode", "hybrid")),
        timeout_seconds=float(app_config.get("chat_api_timeout_seconds", 60)),
        max_retries=int(app_config.get("chat_api_max_retries", 3)),
        retry_backoff_seconds=float(app_config.get("chat_api_retry_backoff_seconds", 1.0)),
    )
