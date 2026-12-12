"""LLM service unit tests with fake OpenAI-compatible client (`llm_service.py`)."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import httpx2
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
)
import pytest

from llm_service import QuizGenerationError, generate_quiz
from mock_bank import generate_mock_quiz
from schemas import QuizRequest


def _sample_quiz_json(subject: str = "Python Basics", topic: str = "Loops", count: int = 5) -> str:
    req = QuizRequest(subject=subject, topic=topic, difficulty="Easy", num_questions=count)
    payload, _ = generate_mock_quiz(req, seed=123)
    return json.dumps(payload.model_dump())


class _FakeCompletions:
    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=str(outcome)))]
        )


class _FakeOpenAIClient:
    def __init__(self, outcomes: list[object]) -> None:
        self.completions = _FakeCompletions(outcomes)
        self.chat = SimpleNamespace(completions=self.completions)


def _http_response(status: int, message: str = "provider error") -> httpx2.Response:
    request = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    return httpx2.Response(status_code=status, request=request, json={"error": {"message": message}})


def test_live_llm_valid_json_succeeds_without_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-live-token-001")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    client = _FakeOpenAIClient([_sample_quiz_json()])

    res = generate_quiz(req, client=client)
    assert res.mode == "LIVE_LLM"
    assert res.validation_status == "VALIDATED"
    assert res.attempts == 1
    assert res.repaired is False
    assert len(res.payload.questions) == 5


def test_live_llm_strips_markdown_code_fences_and_trailing_prose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-live-token-002")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    fenced = f"Sure! Here is your quiz:\n```json\n{_sample_quiz_json()}\n```\nLet me know if you need more."
    client = _FakeOpenAIClient([fenced])

    res = generate_quiz(req, client=client)
    assert res.mode == "LIVE_LLM"
    assert res.attempts == 1
    assert len(res.payload.questions) == 5


def test_live_llm_malformed_then_valid_triggers_single_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-live-token-003")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    broken = '{"subject": "Python Basics", "questions": "not a list"}'
    client = _FakeOpenAIClient([broken, _sample_quiz_json()])

    res = generate_quiz(req, client=client)
    assert res.mode == "LIVE_LLM"
    assert res.validation_status == "REPAIRED"
    assert res.attempts == 2
    assert res.repaired is True
    assert len(client.completions.calls) == 2


def test_live_llm_malformed_twice_raises_clean_generation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-live-token-004")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    client = _FakeOpenAIClient(["not json at all", "{still: invalid json"])

    with pytest.raises(QuizGenerationError) as exc_info:
        generate_quiz(req, client=client)
    assert "repair attempt" in exc_info.value.user_message.lower()
    assert len(client.completions.calls) == 2


def test_live_llm_retries_without_response_format_if_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "unit-test-live-token-005")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    bad_req = BadRequestError(
        message="response_format json_object is not supported for this model",
        response=_http_response(400, "response_format unsupported"),
        body=None,
    )
    client = _FakeOpenAIClient([bad_req, _sample_quiz_json()])

    res = generate_quiz(req, client=client)
    assert res.mode == "LIVE_LLM"
    assert "response_format" in client.completions.calls[0]
    assert "response_format" not in client.completions.calls[1]


def test_missing_key_runs_labelled_mock_mode() -> None:
    req = QuizRequest(subject="SQL Fundamentals", topic="Joins", difficulty="Easy", num_questions=5)
    res = generate_quiz(req, seed=55)
    assert res.mode == "MOCK_MODE"
    assert res.validation_status == "MOCK_VALIDATED"
    assert res.model_used == "mock-bank-v2"


def test_api_key_never_leaks_in_error_messages(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_secret = "sk-" + "supersecretunittestkey987654321"
    monkeypatch.setenv("LLM_API_KEY", fake_secret)
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    auth_err = AuthenticationError(
        message=f"Incorrect API key provided: Bearer {fake_secret} ({fake_secret})",
        response=_http_response(401, f"Invalid key {fake_secret}"),
        body=None,
    )
    client = _FakeOpenAIClient([auth_err])

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(QuizGenerationError) as exc_info:
            generate_quiz(req, client=client)
    assert "authentication failed" in exc_info.value.user_message.lower()
    assert fake_secret not in exc_info.value.user_message
    assert fake_secret not in exc_info.value.detail
    assert fake_secret not in caplog.text
    assert "[REDACTED]" in exc_info.value.detail


def test_timeout_rate_limit_and_network_errors_are_friendly_and_redacted(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_secret = "sk-" + "networkratelimitkey123456789"
    monkeypatch.setenv("LLM_API_KEY", fake_secret)
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    http_req = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")

    cases = [
        (APITimeoutError(request=http_req), "timed out"),
        (
            RateLimitError(
                message=f"Rate limit hit using key {fake_secret}",
                response=_http_response(429, "rate limit"),
                body=None,
            ),
            "rate limit",
        ),
        (APIConnectionError(message=f"Network down for Bearer {fake_secret}", request=http_req), "reach"),
    ]
    with caplog.at_level(logging.DEBUG):
        for err, expected_substr in cases:
            with pytest.raises(QuizGenerationError) as exc_info:
                generate_quiz(req, client=_FakeOpenAIClient([err]))
            assert expected_substr in exc_info.value.user_message.lower()
            assert fake_secret not in exc_info.value.user_message
            assert fake_secret not in exc_info.value.detail
            assert fake_secret not in caplog.text
