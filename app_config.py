"""Load non-secret settings from config.yaml (API keys/passwords stay in .env)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"


def _read() -> dict[str, Any]:
    if not CONFIG_PATH.is_file():
        return {}
    with CONFIG_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, dict) else {}


_CONFIG = _read()


def get(key: str, default: Any = None) -> Any:
    return _CONFIG.get(key, default)


def reload() -> None:
    """Re-read config.yaml from disk (picks up manual edits without a restart)."""
    global _CONFIG
    _CONFIG = _read()
