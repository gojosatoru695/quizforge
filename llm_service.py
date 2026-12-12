"""OpenAI-compatible quiz generation service with schema repair, diagnostics, and Mock Mode.

Supports OpenAI, Google Gemini (OpenAI-compat), Groq, OpenRouter, NVIDIA NIM,
and arbitrary OpenAI-compatible endpoints configured strictly via environment
variables (`config.py`). Treats all raw model output as untrusted text and never
leaks credentials in errors, logs, UI messages, or database rows.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import re
import time
from typing import Any, Literal

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    OpenAI,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

import config
from llm_prompts import SYSTEM_PROMPT, build_repair_prompt, build_user_prompt
from mock_bank import generate_mock_quiz
from schemas import QuizPayload, QuizRequest, friendly_errors


class GenerationResult(BaseModel):
    """Structured outcome returned by `generate_quiz` for UI and persistence."""

    payload: QuizPayload
    mode: Literal["LIVE_LLM", "MOCK_MODE"]
    model_used: str
    validation_status: str
    latency_ms: float
    attempts: int
    repaired: bool
    raw_json: str
    notice: str


class ConnectionTestResult(BaseModel):
    """Explicit diagnostic result returned only when Test Connection is triggered."""

    ok: bool
    status: Literal["CONNECTED", "FAILED", "UNCONFIGURED"]
    provider_name: str
    base_url: str
    model: str
    latency_ms: float = 0.0
    message: str
    detail: str = ""
    troubleshooting: str = ""


class QuizGenerationError(RuntimeError):
    """User-facing error raised when Live LLM client creation or generation fails."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


def create_llm_client(cfg: Mapping[str, Any] | None = None) -> OpenAI:
    """Instantiate an OpenAI SDK client from validated environment configuration."""
    active_cfg = dict(cfg) if cfg is not None else config.get_llm_config()
    cfg_errors = config.validate_llm_config(active_cfg)
    if cfg_errors:
        raise QuizGenerationError(cfg_errors[0], detail="; ".join(cfg_errors))

    api_key = str(active_cfg["api_key"])
    base_url = str(active_cfg["base_url"])
    timeout_s = float(active_cfg["timeout_s"])

    try:
        return OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_s,
        )
    except Exception as exc:
        raise QuizGenerationError(
            "Failed to initialize the LLM client cleanly. Verify LLM_BASE_URL and LLM_TIMEOUT_S.",
            detail=config.redact_secret(str(exc), api_key=api_key),
        ) from exc


def extract_json(raw_output: str) -> str:
    """Strip markdown code fences and isolate the outermost JSON `{...}` object."""
    text = raw_output.strip()
    if not text:
        raise ValueError("Model returned an empty response.")

    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, flags=re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    else:
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()

    start_idx = text.find("{")
    end_idx = text.rfind("}")
    if start_idx == -1 or end_idx <= start_idx:
        raise ValueError("Response does not contain a valid JSON object.")
    return text[start_idx : end_idx + 1]


def validate_llm_response(raw_output: str, request: QuizRequest) -> QuizPayload:
    """Extract JSON, lock metadata to request values, enforce count, and validate Pydantic v2."""
    json_str = extract_json(raw_output)
    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Malformed JSON syntax: {exc.msg} (line {exc.lineno}, col {exc.colno})"
        ) from exc

    if not isinstance(parsed, dict):
        raise ValueError("Top-level JSON value must be an object.")

    # Request remains authoritative so echoed header fields cannot mutate quiz metadata.
    parsed["subject"] = request.subject
    parsed["topic"] = request.topic
    parsed["difficulty"] = request.difficulty

    raw_questions = parsed.get("questions")
    if not isinstance(raw_questions, list):
        raise ValueError("Questions: must be a JSON list of MCQ items")

    if len(raw_questions) > request.num_questions:
        parsed["questions"] = raw_questions[: request.num_questions]
    elif len(raw_questions) < request.num_questions:
        raise ValueError(
            f"Questions: expected {request.num_questions} items, received {len(raw_questions)}"
        )

    return QuizPayload.model_validate(parsed)


def _request_completion(
    client: Any,
    model: str,
    messages: list[dict[str, str]],
) -> str:
    """Call OpenAI-compatible chat completions, falling back cleanly if JSON mode is rejected."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
    }
    try:
        response = client.chat.completions.create(**kwargs)
    except BadRequestError as exc:
        err_lower = str(exc).lower()
        if "response_format" in err_lower or "json_object" in err_lower:
            kwargs.pop("response_format", None)
            response = client.chat.completions.create(**kwargs)
        else:
            raise

    content = response.choices[0].message.content
    return content if isinstance(content, str) else ""


def generate_repair_response(
    bad_output: str,
    validation_errors: Sequence[str] | str,
    *,
    client: Any | None = None,
    model: str | None = None,
) -> str:
    """Send a single corrective prompt to repair malformed JSON or schema violations."""
    cfg = config.get_llm_config()
    active_client = client or create_llm_client(cfg)
    active_model = (model or str(cfg["model"])).strip()
    repair_messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_repair_prompt(bad_output, validation_errors)},
    ]
    return _request_completion(active_client, active_model, repair_messages)


def _classify_api_error(
    exc: Exception,
    *,
    api_key: str,
    model: str = "",
) -> tuple[str, str, str]:
    """Return `(user_message, redacted_detail, troubleshooting)` for SDK exceptions."""
    safe_detail = config.redact_secret(str(exc), api_key=api_key)
    err_lower = safe_detail.lower()

    if isinstance(exc, AuthenticationError):
        return (
            "Authentication failed for your LLM API key. Check LLM_API_KEY in `.env` or switch to Mock Mode.",
            safe_detail,
            "Verify LLM_API_KEY has no typos/spaces and belongs to the selected provider endpoint.",
        )

    if isinstance(exc, NotFoundError) or (
        isinstance(exc, BadRequestError)
        and any(tok in err_lower for tok in ("model", "not found", "does not exist", "unsupported"))
    ):
        model_hint = config.redact_secret(model, api_key=api_key) or "configured model"
        return (
            f"Model '{model_hint}' was rejected or is unavailable on this provider endpoint.",
            safe_detail,
            "Verify LLM_MODEL in `.env` matches a valid model ID for your LLM_BASE_URL and account tier.",
        )

    if isinstance(exc, APITimeoutError):
        return (
            "The LLM request timed out before completing. Retry shortly or switch to Mock Mode.",
            safe_detail,
            "Check internet connectivity or increase LLM_TIMEOUT_S (e.g., 60) in `.env`.",
        )

    if isinstance(exc, RateLimitError):
        return (
            "LLM provider rate limit or quota reached. Wait briefly or switch to Mock Mode.",
            safe_detail,
            "Check provider billing/quota limits or select another supported model/provider.",
        )

    if isinstance(exc, APIConnectionError):
        return (
            "Could not reach the configured LLM endpoint. Verify network/LLM_BASE_URL or switch to Mock Mode.",
            safe_detail,
            "Confirm network access and verify LLM_BASE_URL matches the exact OpenAI-compatible path.",
        )

    return (
        "The LLM provider returned an error while processing the request. You can retry or switch to Mock Mode.",
        safe_detail,
        "Verify provider status, LLM_BASE_URL, and LLM_MODEL in `.env`, or use Mock Mode.",
    )


def _map_api_exception(exc: Exception, api_key: str, model: str = "") -> QuizGenerationError:
    """Wrap OpenAI SDK transport/auth/provider exceptions into a redacted QuizGenerationError."""
    user_message, safe_detail, _ = _classify_api_error(exc, api_key=api_key, model=model)
    return QuizGenerationError(user_message, detail=safe_detail)


def _format_failure_details(exc: Exception) -> list[str]:
    if isinstance(exc, ValidationError):
        return friendly_errors(exc)
    return [str(exc)]


def test_llm_connection(*, client: Any | None = None) -> ConnectionTestResult:
    """Run an explicit lightweight connectivity/auth probe against the active provider."""
    cfg = config.get_llm_config()
    cfg_errors = config.validate_llm_config(cfg)
    provider = str(cfg["provider_name"])
    base_url = str(cfg["base_url"])
    model = str(cfg["model"])
    api_key = str(cfg["api_key"])

    if cfg_errors:
        return ConnectionTestResult(
            ok=False,
            status="UNCONFIGURED",
            provider_name=provider,
            base_url=base_url,
            model=model,
            latency_ms=0.0,
            message=cfg_errors[0],
            detail="; ".join(cfg_errors),
            troubleshooting="Copy `.env.example` to `.env`, set LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL, then restart Streamlit.",
        )

    start_ns = time.perf_counter_ns()
    try:
        active_client = client or create_llm_client(cfg)
        probe_kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": "Reply with OK."}],
            "max_tokens": 12,
            "temperature": 0.0,
        }
        try:
            active_client.chat.completions.create(**probe_kwargs)
        except BadRequestError as exc:
            err_lower = str(exc).lower()
            if "max_tokens" in err_lower or "max_completion_tokens" in err_lower:
                probe_kwargs.pop("max_tokens", None)
                probe_kwargs["max_completion_tokens"] = 16
                active_client.chat.completions.create(**probe_kwargs)
            else:
                raise
    except QuizGenerationError as exc:
        latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 1)
        return ConnectionTestResult(
            ok=False,
            status="FAILED",
            provider_name=provider,
            base_url=base_url,
            model=model,
            latency_ms=latency_ms,
            message=exc.user_message,
            detail=config.redact_secret(exc.detail, api_key=api_key),
            troubleshooting="Verify `.env` provider URL, API key, and model selection.",
        )
    except (
        AuthenticationError,
        NotFoundError,
        BadRequestError,
        APITimeoutError,
        RateLimitError,
        APIConnectionError,
        APIError,
    ) as exc:
        latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 1)
        msg, safe_detail, help_text = _classify_api_error(exc, api_key=api_key, model=model)
        return ConnectionTestResult(
            ok=False,
            status="FAILED",
            provider_name=provider,
            base_url=base_url,
            model=model,
            latency_ms=latency_ms,
            message=msg,
            detail=safe_detail,
            troubleshooting=help_text,
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 1)
        return ConnectionTestResult(
            ok=False,
            status="FAILED",
            provider_name=provider,
            base_url=base_url,
            model=model,
            latency_ms=latency_ms,
            message="Unexpected error while testing provider connection.",
            detail=config.redact_secret(str(exc), api_key=api_key),
            troubleshooting="Check LLM_BASE_URL, LLM_API_KEY, and network access or continue in Mock Mode.",
        )

    latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 1)
    safe_model = config.redact_secret(model, api_key=api_key)
    return ConnectionTestResult(
        ok=True,
        status="CONNECTED",
        provider_name=provider,
        base_url=base_url,
        model=safe_model,
        latency_ms=latency_ms,
        message=f"Connected to {provider} ({safe_model}) in {latency_ms:.0f} ms.",
    )


def generate_quiz(
    request: QuizRequest | dict[str, Any],
    force_mock: bool = False,
    seed: int | None = None,
    *,
    client: Any | None = None,
) -> GenerationResult:
    """Generate a strictly validated quiz in either `LIVE_LLM` or `MOCK_MODE`."""
    req = request if isinstance(request, QuizRequest) else QuizRequest.model_validate(request)
    start_ns = time.perf_counter_ns()

    if force_mock or not config.has_live_llm():
        payload, notice = generate_mock_quiz(req, seed=seed)
        latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
        return GenerationResult(
            payload=payload,
            mode="MOCK_MODE",
            model_used="mock-bank-v2",
            validation_status="MOCK_VALIDATED",
            latency_ms=latency_ms,
            attempts=1,
            repaired=False,
            raw_json=payload.model_dump_json(indent=2),
            notice=notice,
        )

    cfg = config.get_llm_config()
    api_key = str(cfg["api_key"])
    model = str(cfg["model"])
    safe_model = config.redact_secret(model, api_key=api_key)
    provider = str(cfg["provider_name"])

    active_client = client or create_llm_client(cfg)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(req)},
    ]

    last_raw = ""
    last_errors: list[str] = []

    # Allow initial attempt + exactly ONE corrective repair attempt for schema/JSON issues.
    for attempt_num in (1, 2):
        try:
            if attempt_num == 1:
                raw_content = _request_completion(active_client, model, messages)
            else:
                raw_content = generate_repair_response(
                    last_raw,
                    last_errors,
                    client=active_client,
                    model=model,
                )
        except (
            AuthenticationError,
            NotFoundError,
            BadRequestError,
            APITimeoutError,
            RateLimitError,
            APIConnectionError,
            APIError,
        ) as exc:
            raise _map_api_exception(exc, api_key=api_key, model=model) from exc

        last_raw = raw_content
        try:
            payload = validate_llm_response(raw_content, req)
            latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
            repaired = attempt_num == 2
            return GenerationResult(
                payload=payload,
                mode="LIVE_LLM",
                model_used=safe_model,
                validation_status="REPAIRED" if repaired else "VALIDATED",
                latency_ms=latency_ms,
                attempts=attempt_num,
                repaired=repaired,
                raw_json=payload.model_dump_json(indent=2),
                notice=(
                    f"Generated via {provider} ({safe_model}) — schema repaired automatically on retry."
                    if repaired
                    else f"Generated via {provider} ({safe_model})."
                ),
            )
        except (ValidationError, ValueError) as exc:
            last_errors = _format_failure_details(exc)
            if attempt_num == 1:
                continue

    safe_detail = config.redact_secret("; ".join(last_errors), api_key=api_key)
    raise QuizGenerationError(
        "The LLM returned invalid quiz output even after an automatic repair attempt. "
        "Switch to Mock Mode or try generating again.",
        detail=safe_detail,
    )
