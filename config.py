"""Runtime environment configuration for QuizForge AI.

Loads `.env` once via `python-dotenv`, exposes LLM provider settings with safe
defaults, resolves SQLite DB paths dynamically at call time for test isolation,
and strictly avoids logging or exposing API secrets.
"""

from __future__ import annotations

import os
from pathlib import Path
import re

from dotenv import load_dotenv

load_dotenv(override=False)

_PROJECT_ROOT = Path(__file__).resolve().parent
_DEFAULT_DB_NAME = "quiz_app.db"
_DEFAULT_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"
_DEFAULT_TIMEOUT_S = 45.0

_PLACEHOLDER_KEYS = frozenset(
    {
        "your_api_key",
        "your_api_key_here",
        "your-api-key",
        "your-api-key-here",
        "your_key_here",
        "sk-your-key",
        "sk-your-api-key",
        "replace_me",
        "changeme",
        "placeholder",
        "none",
        "null",
        "todo",
        "xxx",
        "api_key_here",
        "insert_key_here",
    }
)


def _parse_timeout(raw_value: str | None) -> float:
    """Parse timeout seconds defensively so malformed env strings cannot crash startup."""
    if not raw_value:
        return _DEFAULT_TIMEOUT_S
    try:
        parsed = float(raw_value.strip())
        return parsed if parsed > 0 else _DEFAULT_TIMEOUT_S
    except ValueError:
        return _DEFAULT_TIMEOUT_S


LLM_API_KEY: str = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "").strip() or _DEFAULT_BASE_URL
LLM_MODEL: str = os.getenv("LLM_MODEL", "").strip() or _DEFAULT_MODEL
LLM_TIMEOUT_S: float = _parse_timeout(os.getenv("LLM_TIMEOUT_S") or os.getenv("LLM_TIMEOUT_SECONDS"))


def get_llm_api_key() -> str:
    """Read the active LLM API key from environment (or module setting) at call time."""
    if "LLM_API_KEY" in os.environ:
        return os.environ["LLM_API_KEY"].strip()
    return LLM_API_KEY


def get_llm_base_url() -> str:
    """Read the OpenAI-compatible base URL at call time with OpenAI fallback."""
    env_val = os.getenv("LLM_BASE_URL", "").strip()
    return env_val or LLM_BASE_URL or _DEFAULT_BASE_URL


def get_llm_model() -> str:
    """Read the configured LLM model identifier at call time."""
    env_val = os.getenv("LLM_MODEL", "").strip()
    return env_val or LLM_MODEL or _DEFAULT_MODEL


def get_llm_timeout_s() -> float:
    """Read request timeout in seconds at call time."""
    env_val = os.getenv("LLM_TIMEOUT_S") or os.getenv("LLM_TIMEOUT_SECONDS")
    return _parse_timeout(env_val) if env_val else LLM_TIMEOUT_S


def get_db_path() -> Path:
    """Resolve the SQLite database path at call time so tests can inject a temp DB."""
    env_path = os.getenv("QUIZ_DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    return _PROJECT_ROOT / _DEFAULT_DB_NAME


def _is_placeholder_key(key: str) -> bool:
    """Reject empty or template placeholder strings copied directly from docs."""
    lowered = key.strip().lower()
    if not lowered or lowered in _PLACEHOLDER_KEYS:
        return True
    if lowered.startswith("<") and lowered.endswith(">"):
        return True
    if lowered.startswith("your_") or lowered.startswith("your-"):
        return True
    return False


def has_live_llm(api_key: str | None = None) -> bool:
    """Return True only when a non-empty, non-placeholder LLM API key is configured."""
    candidate = get_llm_api_key() if api_key is None else api_key.strip()
    return not _is_placeholder_key(candidate)


def redact_secret(text: str, api_key: str | None = None) -> str:
    """Scrub API keys and bearer tokens before logging or rendering error details."""
    sanitized = text
    active_key = get_llm_api_key() if api_key is None else api_key.strip()
    if active_key:
        sanitized = sanitized.replace(active_key, "[REDACTED]")
    sanitized = re.sub(
        r"(Bearer\s+)[A-Za-z0-9._-]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"\b(?:sk|AIza|gsk_|or-)[A-Za-z0-9_-]{8,}\b",
        "[REDACTED]",
        sanitized,
    )
    return sanitized
