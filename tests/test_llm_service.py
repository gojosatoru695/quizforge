"""LLM service unit tests with fake OpenAI-compatible client (`llm_service.py`)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx2
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    RateLimitError,
)
import pytest

import config
import db
import llm_service
from llm_service import (
    QuizGenerationError,
    create_llm_client,
    extract_json,
    generate_quiz,
    generate_repair_response,
    validate_llm_response,
)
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


@pytest.mark.parametrize(
    "placeholder_key",
    [
        "",
        "   ",
        "your_api_key",
        "replace_me",
        "replace_with_your_actual_api_key",
        "xxxx",
    ],
)
def test_placeholder_and_invalid_config_rejected(
    monkeypatch: pytest.MonkeyPatch,
    placeholder_key: str,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", placeholder_key)
    assert config.has_live_llm() is False
    errors = config.validate_llm_config()
    assert errors
    with pytest.raises(QuizGenerationError):
        create_llm_client()


def test_dotenv_loads_from_project_root_regardless_of_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_env = tmp_path / ".env"
    fake_env.write_text(
        "LLM_API_KEY=dotenv-test-token-7788\n"
        "LLM_BASE_URL=https://openrouter.ai/api/v1\n"
        "LLM_MODEL=openai/gpt-4o-mini\n"
        "LLM_TIMEOUT_S=30\n",
        encoding="utf-8",
    )
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    monkeypatch.chdir(other_dir)
    monkeypatch.setattr(config, "_ENV_PATH", fake_env)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_TIMEOUT_S", raising=False)

    assert config.load_project_env(override=True) is True
    cfg = config.get_llm_config()
    assert cfg["base_url"] == "https://openrouter.ai/api/v1"
    assert cfg["model"] == "openai/gpt-4o-mini"
    assert cfg["timeout_s"] == 30.0
    assert cfg["provider_name"] == "OpenRouter"
    assert config.has_live_llm() is True


@pytest.mark.parametrize(
    ("base_url", "model", "expected_provider"),
    [
        ("https://api.openai.com/v1", "gpt-4o-mini", "OpenAI"),
        ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-2.5-flash", "Google Gemini"),
        ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "Groq"),
        ("https://openrouter.ai/api/v1", "openai/gpt-4o-mini", "OpenRouter"),
        ("https://integrate.api.nvidia.com/v1", "nvidia/llama-3.1-nemotron-70b-instruct", "NVIDIA NIM"),
    ],
)
def test_create_client_and_generate_passes_exact_base_url_and_model(
    monkeypatch: pytest.MonkeyPatch,
    base_url: str,
    model: str,
    expected_provider: str,
) -> None:
    captured_init: dict[str, object] = {}
    sample_json = _sample_quiz_json()

    class _FakeSDKClient:
        def __init__(self, *, api_key: str, base_url: str, timeout: float) -> None:
            captured_init["api_key"] = api_key
            captured_init["base_url"] = base_url
            captured_init["timeout"] = timeout
            self.completions = _FakeCompletions([sample_json])
            self.chat = SimpleNamespace(completions=self.completions)

    monkeypatch.setenv("LLM_API_KEY", "provider-test-token-12345")
    monkeypatch.setenv("LLM_BASE_URL", base_url)
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("LLM_TIMEOUT_S", "52")
    monkeypatch.setattr(llm_service, "OpenAI", _FakeSDKClient)

    cfg = config.get_llm_config()
    assert cfg["provider_name"] == expected_provider

    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    res = generate_quiz(req)

    assert captured_init["base_url"] == base_url
    assert captured_init["timeout"] == 52.0
    assert res.mode == "LIVE_LLM"
    assert res.model_used == model
    assert res.payload.questions and res.payload.subject == "Python Basics"


def test_connection_probe_distinguishes_success_auth_model_rate_timeout_network(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_secret = "nvapi-" + "probeSecretKey9988776655"
    monkeypatch.setenv("LLM_API_KEY", fake_secret)
    monkeypatch.setenv("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("LLM_MODEL", "nvidia/llama-3.1-nemotron-70b-instruct")

    ok_res = llm_service.test_llm_connection(client=_FakeOpenAIClient(["OK"]))
    assert ok_res.ok is True
    assert ok_res.status == "CONNECTED"
    assert ok_res.provider_name == "NVIDIA NIM"

    http_req = httpx2.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions")
    failure_cases = [
        (
            AuthenticationError("Bad key", response=_http_response(401, fake_secret), body=None),
            "authentication failed",
        ),
        (
            NotFoundError("Unknown model", response=_http_response(404, "model not found"), body=None),
            "unavailable",
        ),
        (
            RateLimitError("Too many requests", response=_http_response(429, "rate limit"), body=None),
            "rate limit",
        ),
        (
            APITimeoutError(request=http_req),
            "timed out",
        ),
        (
            APIConnectionError(message=f"DNS fail with {fake_secret}", request=http_req),
            "reach",
        ),
    ]
    with caplog.at_level(logging.DEBUG):
        for exc, expected_msg in failure_cases:
            res = llm_service.test_llm_connection(client=_FakeOpenAIClient([exc]))
            assert res.ok is False
            assert res.status == "FAILED"
            assert expected_msg in res.message.lower()
            assert fake_secret not in res.message
            assert fake_secret not in res.detail
            assert fake_secret not in caplog.text


def test_live_and_mock_switching_persists_cleanly_to_sqlite_without_secret_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db.init_db()
    secret = "sk-" + "sqliteIsolationSecretKey999"
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    req_live = QuizRequest(subject="SQL Fundamentals", topic="Joins", difficulty="Easy", num_questions=5)
    live_client = _FakeOpenAIClient([_sample_quiz_json(subject="SQL Fundamentals", topic="Joins")])
    live_res = generate_quiz(req_live, force_mock=False, client=live_client)
    live_quiz_id = db.save_quiz(live_res.payload, live_res)

    live_q = db.get_quiz_with_questions(live_quiz_id)
    assert live_q is not None
    attempt_id = db.save_attempt(
        live_quiz_id,
        "Aarav Sharma",
        {q["question_id"]: q["correct_option"] for q in live_q["questions"]},
    )

    # Switch to Mock Mode cleanly and generate a second quiz.
    req_mock = QuizRequest(subject="Operating Systems", topic="Deadlocks", difficulty="Medium", num_questions=5)
    mock_res = generate_quiz(req_mock, force_mock=True, seed=17)
    mock_quiz_id = db.save_quiz(mock_res.payload, mock_res)
    assert mock_quiz_id != live_quiz_id

    logs = db.get_table_preview("generation_logs", limit=10)
    assert any(row["mode"] == "LIVE_LLM" and row["quiz_id"] == live_quiz_id for row in logs)
    assert any(row["mode"] == "MOCK_MODE" and row["quiz_id"] == mock_quiz_id for row in logs)
    assert all(secret not in str(row) for row in logs)

    # Existing attempt created under Live quiz stays intact after switching to Mock.
    attempt_details = db.get_attempt_details(attempt_id)
    assert attempt_details is not None
    assert attempt_details["percentage"] == 100.0


def test_extract_validate_and_standalone_repair_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "helper-test-token-4567")
    req = QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=5)
    fenced = f"Intro prose\n```json\n{_sample_quiz_json()}\n```\nClosing."
    assert extract_json(fenced).startswith("{")
    validated = validate_llm_response(fenced, req)
    assert len(validated.questions) == 5

    fake_client = _FakeOpenAIClient([_sample_quiz_json()])
    repaired_raw = generate_repair_response("{bad", ["Topic: bad"], client=fake_client, model="gpt-4o-mini")
    assert validate_llm_response(repaired_raw, req).topic == "Loops"
