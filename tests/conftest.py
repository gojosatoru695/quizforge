"""Shared pytest fixtures ensuring temporary DB isolation and offline safety."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

# Ensure the project root is always importable regardless of pytest invocation path.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point `QUIZ_DB_PATH` to a fresh temporary SQLite file and clear LLM credentials."""
    temp_db = tmp_path / "test_quiz_app.db"
    monkeypatch.setenv("QUIZ_DB_PATH", str(temp_db))
    monkeypatch.setenv("LLM_API_KEY", "")
    return temp_db
