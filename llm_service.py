"""OpenAI-compatible quiz generation service with JSON repair and Mock Mode fallback.

Reads `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` from environment variables
via `python-dotenv`. When `LLM_API_KEY` is missing or `force_mock=True`, serves
deterministic, Pydantic-validated university MCQs via `mock_bank.py`.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    RateLimitError,
)
from pydantic import ValidationError

from mock_bank import generate_mock_quiz
from schemas import QuizPayload, QuizRequest

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_TEMPERATURE = 0.3
DEFAULT_TIMEOUT_SECONDS = 45.0
DEFAULT_MAX_RETRIES = 1
MOCK_MODEL_NAME = "mock-university-bank-v1"

SYSTEM_PROMPT = """You are an undergraduate university professor and assessment architect.
Generate rigorous, unambiguous conceptual multiple-choice questions (MCQs) strictly tailored to the requested subject, topic, difficulty, and exact question count.

PEDAGOGICAL STANDARDS:
- Difficulty "Easy": test foundational definitions, core mechanics, syntax/rules, and direct conceptual recall.
- Difficulty "Medium": test multi-step reasoning, edge cases, architectural trade-offs, debugging, or subtle misconceptions.
- Every question must have exactly 4 plausible, distinct options (option_a, option_b, option_c, option_d).
- Avoid trivial or ambiguous crutches such as "All of the above" or "None of the above".
- Distribute correct_option cleanly across "A", "B", "C", and "D".
- Each explanation must concisely clarify why the correct option works and address the key distractor misconception (>= 15 characters).

STRICT OUTPUT CONTRACT:
Return ONLY a single valid JSON object matching this exact schema — NO markdown fences (no ```json), NO preamble, NO trailing commentary:
{
  "subject": "<string>",
  "topic": "<string>",
  "difficulty": "Easy" | "Medium",
  "questions": [
    {
      "question_text": "<string, min 10 chars>",
      "option_a": "<string, non-empty>",
      "option_b": "<string, non-empty>",
      "option_c": "<string, non-empty>",
      "option_d": "<string, non-empty>",
      "correct_option": "A" | "B" | "C" | "D",
      "explanation": "<string, min 15 chars>"
    }
  ]
}"""


class LLMGenerationError(RuntimeError):
    """User-friendly error raised when live LLM generation fails after retry."""

    def __init__(self, message: str, can_fallback_to_mock: bool = True) -> None:
        super().__init__(message)
        self.can_fallback_to_mock = can_fallback_to_mock


def _redact_secrets(text: str, api_key: str = "") -> str:
    """Scrub API keys or bearer tokens from any error string before surfacing."""
    sanitized = text
    if api_key:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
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


def _load_env_settings() -> dict[str, Any]:
    """Load runtime LLM configuration from `.env` and process environment."""
    load_dotenv(override=False)

    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODEL

    try:
        temperature = float(os.getenv("LLM_TEMPERATURE", str(DEFAULT_TEMPERATURE)))
    except ValueError:
        temperature = DEFAULT_TEMPERATURE

    try:
        timeout_seconds = float(
            os.getenv("LLM_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS))
        )
    except ValueError:
        timeout_seconds = DEFAULT_TIMEOUT_SECONDS

    try:
        max_retries = max(0, int(os.getenv("LLM_MAX_RETRIES", str(DEFAULT_MAX_RETRIES))))
    except ValueError:
        max_retries = DEFAULT_MAX_RETRIES

    return {
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "temperature": temperature,
        "timeout_seconds": timeout_seconds,
        "max_retries": max_retries,
    }


def get_llm_runtime_config() -> dict[str, Any]:
    """Return safe, non-secret provider metadata for UI status badges."""
    settings = _load_env_settings()
    has_key = bool(settings["api_key"])
    parsed_url = urlparse(settings["base_url"])
    endpoint_host = parsed_url.netloc or settings["base_url"]
    return {
        "has_api_key": has_key,
        "mode": "LIVE_LLM" if has_key else "MOCK_MODE",
        "model": settings["model"] if has_key else MOCK_MODEL_NAME,
        "configured_model": settings["model"],
        "endpoint_host": endpoint_host,
    }


def _strip_markdown_fences(raw_text: str) -> str:
    """Remove accidental markdown code fences surrounding JSON output."""
    text = raw_text.strip()
    fenced_match = re.search(
        r"```(?:json)?\s*([\s\S]*?)\s*```",
        text,
        flags=re.IGNORECASE,
    )
    if fenced_match:
        return fenced_match.group(1).strip()

    # Fallback strip if only an opening or closing fence appeared.
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _extract_json_block(cleaned_text: str) -> str:
    """Isolate the outermost JSON object or array if surrounded by stray prose."""
    obj_start = cleaned_text.find("{")
    obj_end = cleaned_text.rfind("}")
    arr_start = cleaned_text.find("[")
    arr_end = cleaned_text.rfind("]")

    if obj_start != -1 and obj_end > obj_start:
        if arr_start == -1 or obj_start < arr_start:
            return cleaned_text[obj_start : obj_end + 1]
    if arr_start != -1 and arr_end > arr_start:
        return cleaned_text[arr_start : arr_end + 1]
    return cleaned_text


def _normalize_parsed_payload(raw_obj: Any, request: QuizRequest) -> dict[str, Any]:
    """Normalize minor syntactic wrapper quirks before strict Pydantic validation."""
    if isinstance(raw_obj, list):
        data: dict[str, Any] = {
            "subject": request.subject,
            "topic": request.topic,
            "difficulty": request.difficulty,
            "questions": raw_obj,
        }
    elif isinstance(raw_obj, dict):
        data = dict(raw_obj)
        data.setdefault("subject", request.subject)
        data.setdefault("topic", request.topic)
        data.setdefault("difficulty", request.difficulty)
    else:
        raise ValueError("LLM output must be a JSON object containing a 'questions' list.")

    diff = data.get("difficulty")
    if isinstance(diff, str):
        norm_diff = diff.strip().title()
        if norm_diff in ("Easy", "Medium"):
            data["difficulty"] = norm_diff

    questions = data.get("questions")
    if isinstance(questions, list):
        normalized_questions: list[Any] = []
        for item in questions:
            if not isinstance(item, dict):
                normalized_questions.append(item)
                continue
            item_copy = dict(item)
            opt = item_copy.get("correct_option")
            if isinstance(opt, str):
                cleaned_opt = opt.strip().upper()
                # Normalize "OPTION_A", "OPTION A", "A.", "A)" without masking invalid letters.
                option_prefix_match = re.match(r"^OPTION[_\s-]*([A-D])$", cleaned_opt)
                punct_match = re.match(r"^([A-D])[.):\s]*$", cleaned_opt)
                if option_prefix_match:
                    item_copy["correct_option"] = option_prefix_match.group(1)
                elif punct_match:
                    item_copy["correct_option"] = punct_match.group(1)
            normalized_questions.append(item_copy)
        data["questions"] = normalized_questions

    return data


def parse_and_validate_quiz_json(raw_text: str, request: QuizRequest) -> QuizPayload:
    """Strip fences, parse JSON (with trailing-comma repair), and validate via Pydantic."""
    if not raw_text or not raw_text.strip():
        raise ValueError("Model returned an empty response.")

    stripped = _strip_markdown_fences(raw_text)
    candidate = _extract_json_block(stripped)

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        # Remove trailing commas before } or ] as a safe deterministic syntax fix.
        no_trailing_commas = re.sub(r",\s*([}\]])", r"\1", candidate)
        parsed = json.loads(no_trailing_commas)

    normalized = _normalize_parsed_payload(parsed, request)
    payload = QuizPayload.model_validate(normalized)

    if len(payload.questions) != request.num_questions:
        raise ValueError(
            f"Expected exactly {request.num_questions} questions, "
            f"but received {len(payload.questions)}."
        )
    return payload


def _build_user_prompt(request: QuizRequest) -> str:
    """Construct the structured quiz generation prompt for the instructor request."""
    return (
        f"Generate a university-level multiple-choice quiz with the following parameters:\n"
        f"- Subject: {request.subject}\n"
        f"- Topic: {request.topic}\n"
        f"- Difficulty: {request.difficulty}\n"
        f"- Exact Number of Questions: {request.num_questions}\n\n"
        f"Requirements checklist:\n"
        f"1. Produce exactly {request.num_questions} items in `questions`.\n"
        f"2. All four options per question must be distinct and non-empty.\n"
        f"3. Set `correct_option` strictly to one of \"A\", \"B\", \"C\", or \"D\".\n"
        f"4. Return raw JSON only with zero markdown formatting."
    )


def _build_repair_prompt(
    request: QuizRequest,
    previous_output: str,
    error_detail: str,
) -> str:
    """Create a targeted corrective prompt explaining the exact schema failure."""
    snippet = previous_output.strip()[:2500]
    return (
        f"Your previous JSON response failed strict schema validation.\n"
        f"Validation Error:\n{error_detail}\n\n"
        f"Required Parameters:\n"
        f"- subject: {request.subject!r}\n"
        f"- topic: {request.topic!r}\n"
        f"- difficulty: {request.difficulty!r}\n"
        f"- exact number of questions: {request.num_questions}\n\n"
        f"Previous Output Excerpt:\n{snippet}\n\n"
        f"Fix ONLY the invalid or missing fields and return a single complete, valid JSON object "
        f"matching the exact schema with NO markdown fences and NO extra text."
    )


def _call_chat_completion(
    client: Any,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
) -> str:
    """Invoke OpenAI-compatible chat completions, downgrading JSON mode if unsupported."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    try:
        response = client.chat.completions.create(**kwargs)
    except BadRequestError as exc:
        # Some OpenAI-compatible providers/models reject `response_format` with HTTP 400.
        if "response_format" in str(exc).lower() or "json_object" in str(exc).lower():
            kwargs.pop("response_format", None)
            response = client.chat.completions.create(**kwargs)
        else:
            raise

    content = response.choices[0].message.content
    return content if isinstance(content, str) else ""


def _format_validation_error(exc: Exception) -> str:
    """Format ValidationError / JSONDecodeError cleanly for corrective LLM retry."""
    if isinstance(exc, ValidationError):
        lines: list[str] = []
        for err in exc.errors()[:6]:
            loc = ".".join(str(part) for part in err.get("loc", ()))
            lines.append(f"- {loc or 'root'}: {err.get('msg', 'invalid value')}")
        return "\n".join(lines)
    return str(exc)


def generate_quiz(
    request: QuizRequest | dict[str, Any],
    force_mock: bool = False,
    *,
    client: Any | None = None,
) -> tuple[QuizPayload, dict[str, Any]]:
    """Generate and validate a QuizPayload via Live LLM or transparent Mock Mode.

    Returns:
        `(QuizPayload, metadata)` where metadata contains `mode`, `model_used`,
        `validation_status`, `raw_json`, and `latency_ms`.
    """
    validated_request = (
        request
        if isinstance(request, QuizRequest)
        else QuizRequest.model_validate(request)
    )
    settings = _load_env_settings()
    start_ns = time.perf_counter_ns()

    if force_mock or not settings["api_key"]:
        payload = generate_mock_quiz(validated_request)
        latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
        metadata = {
            "mode": "MOCK_MODE",
            "model_used": MOCK_MODEL_NAME,
            "validation_status": "VALIDATED_MOCK",
            "raw_json": payload.model_dump_json(indent=2),
            "latency_ms": latency_ms,
            "attempts_used": 1,
            "reason": (
                "Mock Mode explicitly enabled"
                if force_mock
                else "LLM_API_KEY not configured"
            ),
        }
        return payload, metadata

    api_key = settings["api_key"]
    active_client = client or OpenAI(
        api_key=api_key,
        base_url=settings["base_url"],
        timeout=settings["timeout_seconds"],
    )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_prompt(validated_request)},
    ]

    max_attempts = 1 + int(settings["max_retries"])
    last_error_text = ""

    for attempt_idx in range(max_attempts):
        try:
            raw_content = _call_chat_completion(
                client=active_client,
                model=settings["model"],
                messages=messages,
                temperature=settings["temperature"],
            )
        except AuthenticationError as exc:
            raise LLMGenerationError(
                "Authentication failed for the configured LLM provider. "
                "Verify LLM_API_KEY and LLM_BASE_URL in your .env file, or switch to Mock Mode.",
                can_fallback_to_mock=True,
            ) from exc
        except RateLimitError as exc:
            raise LLMGenerationError(
                "LLM provider rate limit or quota exceeded. Please wait briefly or switch to Mock Mode.",
                can_fallback_to_mock=True,
            ) from exc
        except (APITimeoutError, APIConnectionError) as exc:
            raise LLMGenerationError(
                "Could not reach the configured LLM endpoint within the timeout window. "
                "Check your network/base URL or continue in Mock Mode.",
                can_fallback_to_mock=True,
            ) from exc
        except APIError as exc:
            safe_detail = _redact_secrets(str(exc), api_key=api_key)
            raise LLMGenerationError(
                f"LLM provider returned an API error ({safe_detail}). "
                "Verify LLM_MODEL and LLM_BASE_URL, or continue in Mock Mode.",
                can_fallback_to_mock=True,
            ) from exc

        try:
            payload = parse_and_validate_quiz_json(raw_content, validated_request)
            latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
            status = "VALIDATED" if attempt_idx == 0 else "REPAIRED_ON_RETRY"
            metadata = {
                "mode": "LIVE_LLM",
                "model_used": settings["model"],
                "validation_status": status,
                "raw_json": payload.model_dump_json(indent=2),
                "latency_ms": latency_ms,
                "attempts_used": attempt_idx + 1,
            }
            return payload, metadata
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error_text = _format_validation_error(exc)
            if attempt_idx + 1 < max_attempts:
                messages = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": _build_repair_prompt(
                            validated_request,
                            raw_content,
                            last_error_text,
                        ),
                    },
                ]
                continue

    safe_err = _redact_secrets(last_error_text, api_key=api_key)
    raise LLMGenerationError(
        f"LLM output failed structured Pydantic validation after retry: {safe_err}",
        can_fallback_to_mock=True,
    )
