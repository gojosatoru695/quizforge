"""OpenAI-compatible quiz generation service with schema repair and Mock Mode.

Reads provider settings via `config.py`, enforces untrusted-input prompt
boundaries via `llm_prompts.py`, validates strict Pydantic v2 payloads via
`schemas.py`, executes at most one corrective repair call on malformed output,
and labels Mock Mode transparently whenever active.
"""

from __future__ import annotations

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
    OpenAI,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

import config
from llm_prompts import SYSTEM_PROMPT, build_repair_prompt, build_user_prompt
from mock_bank import generate_mock_quiz
from schemas import QuizPayload, QuizRequest, friendly_errors


class GenerationResult(BaseModel):
    """Structured outcome returned by `generate_quiz` for UI and logging."""

    payload: QuizPayload
    mode: Literal["LIVE_LLM", "MOCK_MODE"]
    model_used: str
    validation_status: str
    latency_ms: float
    attempts: int
    repaired: bool
    raw_json: str
    notice: str


class QuizGenerationError(RuntimeError):
    """User-facing error raised when Live LLM generation fails cleanly."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


def extract_json(raw_text: str) -> str:
    """Strip markdown code fences and isolate the outermost JSON `{...}` object."""
    text = raw_text.strip()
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


def _parse_and_validate(raw_text: str, request: QuizRequest) -> QuizPayload:
    """Extract JSON, enforce request metadata/question count, and run Pydantic v2."""
    json_str = extract_json(raw_text)
    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON syntax: {exc.msg} (line {exc.lineno}, col {exc.colno})") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Top-level JSON value must be an object.")

    # Force authoritative request metadata rather than trusting echoed LLM header fields.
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
    """Call OpenAI-compatible chat completions, falling back if JSON mode is rejected."""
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


def _map_api_exception(exc: Exception, api_key: str) -> QuizGenerationError:
    """Translate OpenAI SDK transport/auth errors into friendly, redacted errors."""
    safe_detail = config.redact_secret(str(exc), api_key=api_key)
    if isinstance(exc, AuthenticationError):
        return QuizGenerationError(
            "Authentication failed for your LLM API key. Check LLM_API_KEY in `.env` or switch to Mock Mode.",
            detail=safe_detail,
        )
    if isinstance(exc, APITimeoutError):
        return QuizGenerationError(
            "The LLM request timed out before completing. Retry shortly or switch to Mock Mode.",
            detail=safe_detail,
        )
    if isinstance(exc, RateLimitError):
        return QuizGenerationError(
            "LLM provider rate limit or quota reached. Wait briefly or switch to Mock Mode.",
            detail=safe_detail,
        )
    if isinstance(exc, APIConnectionError):
        return QuizGenerationError(
            "Could not reach the configured LLM endpoint. Verify network/LLM_BASE_URL or switch to Mock Mode.",
            detail=safe_detail,
        )
    return QuizGenerationError(
        "The LLM provider returned an error while generating the quiz. You can retry or switch to Mock Mode.",
        detail=safe_detail,
    )


def _format_failure_details(exc: Exception) -> list[str]:
    if isinstance(exc, ValidationError):
        return friendly_errors(exc)
    return [str(exc)]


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

    api_key = config.get_llm_api_key()
    base_url = config.get_llm_base_url()
    model = config.get_llm_model()
    timeout_s = config.get_llm_timeout_s()

    active_client = client or OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout_s,
    )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(req)},
    ]

    last_raw = ""
    last_errors: list[str] = []

    # Allow initial attempt + exactly ONE corrective repair attempt (2 total).
    for attempt_num in (1, 2):
        try:
            raw_content = _request_completion(active_client, model, messages)
        except (
            AuthenticationError,
            APITimeoutError,
            RateLimitError,
            APIConnectionError,
            APIError,
        ) as exc:
            raise _map_api_exception(exc, api_key=api_key) from exc

        last_raw = raw_content
        try:
            payload = _parse_and_validate(raw_content, req)
            latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
            repaired = attempt_num == 2
            return GenerationResult(
                payload=payload,
                mode="LIVE_LLM",
                model_used=model,
                validation_status="REPAIRED" if repaired else "VALIDATED",
                latency_ms=latency_ms,
                attempts=attempt_num,
                repaired=repaired,
                raw_json=payload.model_dump_json(indent=2),
                notice=(
                    "Generated via Live LLM (schema repaired automatically on retry)."
                    if repaired
                    else f"Generated via Live LLM ({model})."
                ),
            )
        except (ValidationError, ValueError) as exc:
            last_errors = _format_failure_details(exc)
            if attempt_num == 1:
                messages = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_repair_prompt(last_raw, last_errors)},
                ]
                continue

    safe_detail = config.redact_secret("; ".join(last_errors), api_key=api_key)
    raise QuizGenerationError(
        "The LLM returned invalid quiz output even after an automatic repair attempt. "
        "Switch to Mock Mode or try generating again.",
        detail=safe_detail,
    )
