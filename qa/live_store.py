"""
Storage for cases added through the frontend's "Run Evaluation" tab - kept
separate from qa/results/results.json + scores.csv (the CLI pipeline's own
output) so re-running `python qa/run_eval.py` never touches or wipes them.
"""

from __future__ import annotations

import json
from pathlib import Path

LIVE_CASES_FILE = Path(__file__).resolve().parent / "results" / "live_cases.json"


def load_live_cases() -> list[dict]:
    if not LIVE_CASES_FILE.exists():
        return []
    try:
        data = json.loads(LIVE_CASES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save(cases: list[dict]) -> None:
    LIVE_CASES_FILE.parent.mkdir(parents=True, exist_ok=True)
    LIVE_CASES_FILE.write_text(json.dumps(cases, indent=2), encoding="utf-8")


def append_live_case(row: dict) -> None:
    cases = load_live_cases()
    cases.append(row)
    _save(cases)


def delete_live_case(case_id: str) -> bool:
    cases = load_live_cases()
    remaining = [c for c in cases if c.get("id") != case_id]
    if len(remaining) == len(cases):
        return False
    _save(remaining)
    return True
