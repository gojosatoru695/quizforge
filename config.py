"""Runtime environment configuration for QuizForge AI.

Loads `.env` deterministically from the project root regardless of the caller's
working directory, validates provider configuration, rejects placeholder keys or
models, resolves SQLite DB paths dynamically for test isolation, and scrubs API
secrets before logging or returning user-facing errors.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent
_ENV_PATH = _PROJECT_ROOT / ".env"

_DEFAULT_DB_NAME = "quiz_app.db"
_DEFAULT_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"
_DEFAULT_TIMEOUT_S = 45.0
_DEFAULT_EMBEDDING_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_EMBEDDING_MODEL = ""
_DEFAULT_EMBEDDING_TIMEOUT_S = 30.0
_DEFAULT_OFFLINE_EMBED_DIMS = 256
_DEFAULT_MAX_UPLOAD_MB = 15
_DEFAULT_AUDIT_PASS_THRESHOLD = 75.0
_DEFAULT_AUDIT_REVISE_THRESHOLD = 50.0
_DEFAULT_MIN_RADAR_SAMPLE = 5
_DEFAULT_ITEM_HEALTH_MIN_SAMPLE = 5
_DEFAULT_ITEM_DISC_MIN_SAMPLE = 6

_DEFAULT_ADAPTIVE_PARAMS: dict[str, float] = {
    "initial_theta": 0.50,
    "min_theta": 0.05,
    "max_theta": 0.95,
    "k_correct_direct": 0.14,
    "k_lucky_guess": 0.05,
    "k_confident_wrong": 0.14,
    "k_uncertain_wrong": 0.07,
    "hint_decay_per_rung": 0.25,
    "time_bonus_max": 0.015,
    "max_step_delta": 0.16,
    "target_success_p": 0.70,
    "stability_min_items": 4.0,
    "stability_band_delta": 0.04,
}

_PLACEHOLDER_KEYS = frozenset(
    {
        "your_api_key",
        "your_api_key_here",
        "your-api-key",
        "your-api-key-here",
        "your_key_here",
        "sk-your-key",
        "sk-your-api-key",
        "sk-placeholder",
        "replace_me",
        "replace-me",
        "replace_with_your_actual_api_key",
        "replace-with-your-actual-api-key",
        "changeme",
        "placeholder",
        "example_key",
        "dummy_key",
        "none",
        "null",
        "todo",
        "xxx",
        "xxxx",
        "xxxxx",
        "api_key_here",
        "insert_key_here",
        "enter_your_key",
    }
)

_PLACEHOLDER_MODELS = frozenset(
    {
        "your_model",
        "your-model",
        "your_model_here",
        "replace_me",
        "replace-me",
        "replace_with_a_supported_model",
        "replace-with-a-supported-model",
        "placeholder",
        "model_here",
        "none",
        "null",
        "xxx",
        "xxxx",
    }
)

_PROVIDER_CATALOG: tuple[tuple[str, str], ...] = (
    ("api.openai.com", "OpenAI"),
    ("generativelanguage.googleapis.com", "Google Gemini"),
    ("api.groq.com", "Groq"),
    ("openrouter.ai", "OpenRouter"),
    ("integrate.api.nvidia.com", "NVIDIA NIM"),
    ("localhost:11434", "Ollama (Local)"),
    ("127.0.0.1:11434", "Ollama (Local)"),
)


def load_project_env(*, override: bool = False) -> bool:
    """Load `.env` from the repository root rather than relying on CWD."""
    if _ENV_PATH.exists():
        return bool(load_dotenv(dotenv_path=_ENV_PATH, override=override))
    return False


load_project_env(override=False)


def _parse_timeout(raw_value: str | None) -> float:
    """Parse timeout seconds defensively so malformed env strings default safely."""
    if not raw_value:
        return _DEFAULT_TIMEOUT_S
    try:
        parsed = float(raw_value.strip())
        return parsed if parsed > 0 else _DEFAULT_TIMEOUT_S
    except ValueError:
        return _DEFAULT_TIMEOUT_S


def _env_or_module(name: str, module_default: str, fallback: str) -> str:
    """Read an env variable dynamically at call time while honoring explicit blanks."""
    if name in os.environ:
        val = os.environ[name].strip()
        return val if val else fallback
    return module_default.strip() or fallback


LLM_API_KEY: str = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "").strip() or _DEFAULT_BASE_URL
LLM_MODEL: str = os.getenv("LLM_MODEL", "").strip() or _DEFAULT_MODEL
LLM_TIMEOUT_S: float = _parse_timeout(os.getenv("LLM_TIMEOUT_S") or os.getenv("LLM_TIMEOUT_SECONDS"))

EMBEDDING_API_KEY: str = os.getenv("EMBEDDING_API_KEY", "").strip()
EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "").strip() or _DEFAULT_EMBEDDING_BASE_URL
EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "").strip() or _DEFAULT_EMBEDDING_MODEL
EMBEDDING_TIMEOUT_S: float = _parse_timeout(os.getenv("EMBEDDING_TIMEOUT_S")) if (os.getenv("EMBEDDING_TIMEOUT_S") or "").strip() else _DEFAULT_EMBEDDING_TIMEOUT_S


def get_env_file_path() -> Path:
    """Return the canonical project-root `.env` path."""
    return _ENV_PATH


def get_llm_api_key() -> str:
    """Read active LLM API key at call time without printing or caching leaks."""
    if "LLM_API_KEY" in os.environ:
        return os.environ["LLM_API_KEY"].strip()
    return LLM_API_KEY


def get_llm_base_url() -> str:
    """Read OpenAI-compatible base URL at call time with safe OpenAI fallback."""
    return _env_or_module("LLM_BASE_URL", LLM_BASE_URL, _DEFAULT_BASE_URL)


def get_llm_model() -> str:
    """Read configured LLM model identifier at call time."""
    return _env_or_module("LLM_MODEL", LLM_MODEL, _DEFAULT_MODEL)


def get_llm_timeout_s() -> float:
    """Read request timeout in seconds at call time (supports LLM_TIMEOUT_S & legacy alias)."""
    raw = os.getenv("LLM_TIMEOUT_S")
    if raw is None:
        raw = os.getenv("LLM_TIMEOUT_SECONDS")
    return _parse_timeout(raw) if raw is not None else LLM_TIMEOUT_S


def get_db_path() -> Path:
    """Resolve SQLite DB path at call time so tests can inject an isolated file."""
    env_path = os.getenv("QUIZ_DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    return _PROJECT_ROOT / _DEFAULT_DB_NAME


def infer_provider_name(base_url: str) -> str:
    """Map known OpenAI-compatible endpoints to concise provider display names."""
    host = (urlparse(base_url).netloc or "").lower()
    for domain, label in _PROVIDER_CATALOG:
        if domain in host:
            return label
    return "OpenAI-Compatible"


def _is_placeholder_key(key: str) -> bool:
    """Reject empty strings, repeated filler chars, and documentation placeholders."""
    lowered = key.strip().lower()
    if not lowered or lowered in _PLACEHOLDER_KEYS:
        return True
    if lowered.startswith("<") and lowered.endswith(">"):
        return True
    if lowered.startswith(("your_", "your-", "replace_", "replace-", "placeholder", "example_")):
        return True
    if re.fullmatch(r"x{3,}|[*._-]{3,}", lowered):
        return True
    return False


def _is_placeholder_model(model: str) -> bool:
    """Reject missing or obvious template placeholder model strings."""
    lowered = model.strip().lower()
    if not lowered or lowered in _PLACEHOLDER_MODELS:
        return True
    if lowered.startswith("<") and lowered.endswith(">"):
        return True
    if lowered.startswith(("your_", "your-", "replace_", "replace-", "placeholder")):
        return True
    return False


def _is_valid_base_url(base_url: str) -> bool:
    """Validate that `LLM_BASE_URL` uses HTTP(S) and includes a host."""
    parsed = urlparse(base_url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc.strip())


def get_llm_config() -> dict[str, Any]:
    """Return normalized provider settings (treat `api_key` strictly as internal)."""
    api_key = get_llm_api_key()
    base_url = get_llm_base_url()
    model = get_llm_model()
    timeout_s = get_llm_timeout_s()
    return {
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "timeout_s": timeout_s,
        "provider_name": infer_provider_name(base_url),
        "env_file_exists": _ENV_PATH.exists(),
    }


def get_llm_config_fingerprint() -> str:
    """Return a non-reversible digest of current LLM settings for UI state invalidation."""
    cfg = get_llm_config()
    raw = f"{cfg['base_url']}|{cfg['model']}|{cfg['timeout_s']}|{cfg['api_key']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def validate_llm_config(cfg: dict[str, Any] | None = None) -> list[str]:
    """Return friendly configuration validation errors; empty list means valid."""
    current = cfg if cfg is not None else get_llm_config()
    errors: list[str] = []

    api_key = str(current.get("api_key", "") or "").strip()
    base_url = str(current.get("base_url", "") or "").strip()
    model = str(current.get("model", "") or "").strip()

    if not api_key:
        errors.append("LLM_API_KEY is missing. Set a provider key in `.env` and restart Streamlit.")
    elif _is_placeholder_key(api_key):
        errors.append("LLM_API_KEY is set to a placeholder string. Replace it with a real API key in `.env`.")

    if not base_url or not _is_valid_base_url(base_url):
        errors.append("LLM_BASE_URL must be a valid https:// or http:// OpenAI-compatible base URL.")

    if not model or _is_placeholder_model(model):
        errors.append("LLM_MODEL is invalid or still set to a placeholder. Specify a supported model ID.")

    raw_timeout = os.getenv("LLM_TIMEOUT_S") or os.getenv("LLM_TIMEOUT_SECONDS")
    if raw_timeout is not None and raw_timeout.strip():
        try:
            t_val = float(raw_timeout.strip())
            if t_val <= 0:
                errors.append("LLM_TIMEOUT_S must be a positive number of seconds.")
        except ValueError:
            errors.append("LLM_TIMEOUT_S must be numeric (e.g., 45).")

    return errors


def has_live_llm(api_key: str | None = None) -> bool:
    """Return True only when Live LLM credentials, URL, and model pass validation."""
    if api_key is not None:
        return not _is_placeholder_key(api_key.strip())
    return len(validate_llm_config()) == 0


def redact_secret(text: str, api_key: str | None = None) -> str:
    """Scrub API keys and bearer credentials before logging or displaying diagnostics."""
    sanitized = str(text)
    keys_to_scrub: list[str] = []
    if api_key is not None and api_key.strip():
        keys_to_scrub.append(api_key.strip())
    for env_key in (get_llm_api_key(), get_embedding_api_key(), get_auditor_api_key()):
        if env_key and env_key not in keys_to_scrub:
            keys_to_scrub.append(env_key)
    for secret in keys_to_scrub:
        if not _is_placeholder_key(secret):
            sanitized = sanitized.replace(secret, "[REDACTED]")
    sanitized = re.sub(
        r"(Bearer\s+)[A-Za-z0-9._-]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"\b(?:sk|AIza|gsk_|or-|nvapi-|xai-)[A-Za-z0-9_-]{8,}\b",
        "[REDACTED]",
        sanitized,
    )
    return sanitized


def get_embedding_api_key() -> str:
    """Read dedicated embedding API key at call time (strictly separate from LLM_API_KEY)."""
    if "EMBEDDING_API_KEY" in os.environ:
        return os.environ["EMBEDDING_API_KEY"].strip()
    return EMBEDDING_API_KEY


def get_embedding_base_url() -> str:
    """Read dedicated embedding OpenAI-compatible base URL at call time."""
    return _env_or_module("EMBEDDING_BASE_URL", EMBEDDING_BASE_URL, _DEFAULT_EMBEDDING_BASE_URL)


def get_embedding_model() -> str:
    """Read explicitly configured embedding model identifier at call time."""
    return _env_or_module("EMBEDDING_MODEL", EMBEDDING_MODEL, _DEFAULT_EMBEDDING_MODEL)


def get_embedding_dimensions() -> int | None:
    """Read optional positive EMBEDDING_DIMENSIONS override; None uses provider/default dims."""
    raw = os.getenv("EMBEDDING_DIMENSIONS", "").strip()
    if not raw:
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def get_embedding_timeout_s() -> float:
    """Read embedding endpoint timeout in seconds."""
    raw = os.getenv("EMBEDDING_TIMEOUT_S")
    if raw is not None and raw.strip():
        try:
            parsed = float(raw.strip())
            return parsed if parsed > 0 else _DEFAULT_EMBEDDING_TIMEOUT_S
        except ValueError:
            return _DEFAULT_EMBEDDING_TIMEOUT_S
    return EMBEDDING_TIMEOUT_S


def get_max_upload_mb() -> int:
    """Read configurable max course-material file upload size in megabytes."""
    raw = os.getenv("COURSE_MAX_UPLOAD_MB", "").strip()
    if raw:
        try:
            val = int(raw)
            return max(1, min(val, 100))
        except ValueError:
            return _DEFAULT_MAX_UPLOAD_MB
    return _DEFAULT_MAX_UPLOAD_MB


def get_max_upload_bytes() -> int:
    """Return max permitted course-material upload size in bytes."""
    return get_max_upload_mb() * 1024 * 1024


def get_embedding_config() -> dict[str, Any]:
    """Return dedicated embedding provider settings (separate from chat LLM config)."""
    api_key = get_embedding_api_key()
    base_url = get_embedding_base_url()
    model = get_embedding_model()
    dims = get_embedding_dimensions()
    return {
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "dimensions": dims,
        "timeout_s": get_embedding_timeout_s(),
        "provider_name": infer_provider_name(base_url),
        "offline_dimensions": _DEFAULT_OFFLINE_EMBED_DIMS,
    }


def validate_embedding_config(cfg: dict[str, Any] | None = None) -> list[str]:
    """Return friendly errors if online embeddings are not explicitly configured."""
    current = cfg if cfg is not None else get_embedding_config()
    errors: list[str] = []

    api_key = str(current.get("api_key", "") or "").strip()
    base_url = str(current.get("base_url", "") or "").strip()
    model = str(current.get("model", "") or "").strip()

    if not api_key:
        errors.append("EMBEDDING_API_KEY is missing. Offline hashed TF-IDF lexical retrieval is active.")
    elif _is_placeholder_key(api_key):
        errors.append("EMBEDDING_API_KEY is a placeholder string. Set a real key to use neural embeddings.")

    if not base_url or not _is_valid_base_url(base_url):
        errors.append("EMBEDDING_BASE_URL must be a valid https:// or http:// endpoint URL.")

    if not model or _is_placeholder_model(model):
        errors.append("EMBEDDING_MODEL is not configured. Specify an explicit embedding model ID.")

    raw_dims = os.getenv("EMBEDDING_DIMENSIONS", "").strip()
    if raw_dims:
        try:
            if int(raw_dims) <= 0:
                errors.append("EMBEDDING_DIMENSIONS must be a positive integer.")
        except ValueError:
            errors.append("EMBEDDING_DIMENSIONS must be numeric.")

    return errors


def has_live_embeddings() -> bool:
    """Return True only when dedicated embedding endpoint credentials & model are valid."""
    return len(validate_embedding_config()) == 0


def get_auditor_api_key() -> str:
    """Read dedicated auditor key or fall back cleanly to configured LLM_API_KEY."""
    explicit = os.getenv("AUDITOR_API_KEY", "").strip()
    if explicit:
        return explicit
    return get_llm_api_key()


def get_auditor_llm_config() -> dict[str, Any]:
    """Return independent auditor LLM configuration (distinct model/provider when configured)."""
    api_key = get_auditor_api_key()
    base_url = os.getenv("AUDITOR_BASE_URL", "").strip() or get_llm_base_url()
    model = os.getenv("AUDITOR_MODEL", "").strip() or get_llm_model()
    raw_timeout = os.getenv("AUDITOR_TIMEOUT_S", "").strip()
    timeout_s = _parse_timeout(raw_timeout) if raw_timeout else get_llm_timeout_s()
    has_distinct = bool(
        os.getenv("AUDITOR_API_KEY", "").strip()
        or os.getenv("AUDITOR_BASE_URL", "").strip()
        or os.getenv("AUDITOR_MODEL", "").strip()
    )
    return {
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "timeout_s": timeout_s,
        "provider_name": infer_provider_name(base_url),
        "distinct_from_generator": has_distinct,
    }


def has_live_auditor() -> bool:
    """Return True only when auditor endpoint key, URL, and model pass validation."""
    return len(validate_llm_config(get_auditor_llm_config())) == 0


def get_audit_pass_threshold() -> float:
    """Minimum quality score (0-100) required for an auditor `pass` verdict."""
    raw = os.getenv("AUDIT_PASS_THRESHOLD", "").strip()
    if raw:
        try:
            return max(40.0, min(95.0, float(raw)))
        except ValueError:
            return _DEFAULT_AUDIT_PASS_THRESHOLD
    return _DEFAULT_AUDIT_PASS_THRESHOLD


def get_audit_revise_threshold() -> float:
    """Minimum score before an audited candidate drops from `revise` to `reject`."""
    raw = os.getenv("AUDIT_REVISE_THRESHOLD", "").strip()
    if raw:
        try:
            val = max(10.0, min(80.0, float(raw)))
            return min(val, get_audit_pass_threshold() - 5.0)
        except ValueError:
            return _DEFAULT_AUDIT_REVISE_THRESHOLD
    return _DEFAULT_AUDIT_REVISE_THRESHOLD


def get_radar_min_sample() -> int:
    """Minimum cohort attempt sample size before Misconception Radar treats shares as reliable."""
    raw = (
        os.getenv("MISCONCEPTION_RADAR_MIN_SAMPLE", "").strip()
        or os.getenv("MIN_RADAR_SAMPLE", "").strip()
    )
    if raw:
        try:
            return max(2, min(50, int(raw)))
        except ValueError:
            return _DEFAULT_MIN_RADAR_SAMPLE
    return _DEFAULT_MIN_RADAR_SAMPLE


def get_adaptive_params() -> dict[str, float]:
    """Return bounded, configurable Elo/Rasch-inspired practice heuristic parameters."""
    params = dict(_DEFAULT_ADAPTIVE_PARAMS)
    env_overrides = {
        "ADAPTIVE_K_CORRECT": "k_correct_direct",
        "ADAPTIVE_K_GUESS": "k_lucky_guess",
        "ADAPTIVE_K_WRONG_CONFIDENT": "k_confident_wrong",
        "ADAPTIVE_K_WRONG_UNCERTAIN": "k_uncertain_wrong",
        "ADAPTIVE_MAX_DELTA": "max_step_delta",
        "ADAPTIVE_TARGET_SUCCESS": "target_success_p",
    }
    for env_key, param_key in env_overrides.items():
        raw = os.getenv(env_key, "").strip()
        if not raw:
            continue
        try:
            val = float(raw)
            if 0.01 <= val <= 0.90:
                params[param_key] = val
        except ValueError:
            continue
    return params


def get_item_health_min_sample() -> int:
    """Minimum item attempt count before empirical difficulty / dead-distractor flags activate."""
    raw = os.getenv("ITEM_HEALTH_MIN_SAMPLE", "").strip()
    if raw:
        try:
            return max(3, min(50, int(raw)))
        except ValueError:
            return _DEFAULT_ITEM_HEALTH_MIN_SAMPLE
    return _DEFAULT_ITEM_HEALTH_MIN_SAMPLE


def get_item_disc_min_sample() -> int:
    """Minimum item attempt count before discrimination / mis-key review flags activate."""
    raw = os.getenv("ITEM_DISC_MIN_SAMPLE", "").strip()
    if raw:
        try:
            return max(4, min(50, int(raw)))
        except ValueError:
            return _DEFAULT_ITEM_DISC_MIN_SAMPLE
    return _DEFAULT_ITEM_DISC_MIN_SAMPLE
