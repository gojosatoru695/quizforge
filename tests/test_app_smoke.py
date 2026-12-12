"""Streamlit AppTest smoke tests across empty/seeded DBs and all 4 workspaces."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

import db
from seed_db import seed_database

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")

WORKSPACES: tuple[str, ...] = (
    "Generate",
    "Student Arena",
    "History & Review",
    "Database & Validation Lab",
)


def _new_app(workspace: str = "Generate") -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=15)
    at.session_state["workspace"] = workspace
    at.session_state["_prev_workspace"] = workspace
    return at


def test_app_renders_all_workspaces_without_exception_on_empty_and_seeded_db() -> None:
    db.init_db()
    for ws in WORKSPACES:
        at = _new_app(ws)
        at.run()
        assert not at.exception, f"Empty DB failed on workspace {ws}: {at.exception}"

    seed_database(reset=False)
    for ws in WORKSPACES:
        at = _new_app(ws)
        at.run()
        assert not at.exception, f"Seeded DB failed on workspace {ws}: {at.exception}"


def test_blank_subject_shows_validation_error_and_writes_nothing() -> None:
    db.init_db()
    before_counts = db.table_counts()
    at = _new_app("Generate")
    at.run()

    at.text_input("subject").set_value("   ")
    at.text_input("topic").set_value("Valid Topic")
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    assert any("Subject:" in elem.value or "Invalid Quiz Parameters" in elem.value for elem in at.markdown)
    assert db.table_counts() == before_counts


def test_live_llm_failure_offers_switch_to_mock_and_retry_without_crash(monkeypatch) -> None:
    import llm_service
    from llm_service import QuizGenerationError

    db.init_db()
    monkeypatch.setenv("LLM_API_KEY", "sk-" + "fake-smoke-test-token-123456")

    real_generate = llm_service.generate_quiz

    def _fake_generate(req, force_mock=False, seed=None, *, client=None):
        if not force_mock:
            raise QuizGenerationError(
                "Authentication failed for your LLM API key.",
                detail="HTTP 401 [REDACTED]",
            )
        return real_generate(req, force_mock=True, seed=seed)

    monkeypatch.setattr("views.studio.generate_quiz", _fake_generate)

    at = _new_app("Generate")
    at.run()
    at.text_input("subject").set_value("Python Basics")
    at.text_input("topic").set_value("Functions and Scope")
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    assert any("Authentication failed" in m.value for m in at.markdown)

    at.button("switch_mock_retry_btn").click()
    at.run()

    assert not at.exception
    assert db.table_counts()["quizzes"] == 1
    assert any("MOCK MODE" in m.value for m in at.markdown)


def test_sidebar_navigation_switches_workspaces_with_active_state() -> None:
    seed_database(reset=False)
    at = _new_app("Generate")
    at.run()

    # No duplicate top workspace segmented_control should exist.
    assert len(at.segmented_control) == 1  # Only Difficulty segmented_control in Studio.
    assert "studio_preset_pills" in [getattr(el, "key", None) for el in at.button_group]

    nav_pairs = (
        ("nav_arena", "Student Arena"),
        ("nav_history", "History & Review"),
        ("nav_lab", "Database & Validation Lab"),
        ("nav_generate", "Generate"),
    )
    for btn_key, expected_ws in nav_pairs:
        at.button(btn_key).click()
        at.run()
        assert not at.exception
        assert at.session_state["workspace"] == expected_ws
        assert at.button(btn_key).proto.type == "primary"
        for other_key, _other_ws in nav_pairs:
            if other_key != btn_key:
                assert at.button(other_key).proto.type == "secondary"


def test_studio_preset_pills_and_disabled_live_toggle_without_api_key() -> None:
    db.init_db()
    at = _new_app("Generate")
    at.run()

    engine_radio = at.radio("sidebar_engine_mode")
    assert engine_radio.disabled is True
    assert engine_radio.value == "Mock Mode"
    assert engine_radio.options == ["Live LLM", "Mock Mode"]
    assert any(exp.label == "Demo & engine controls" for exp in at.expander)
    assert any(exp.label == "Setup Live LLM (.env)" for exp in at.expander)
    assert "Live LLM not configured." in "\n".join(m.value for m in at.sidebar.markdown)

    preset_widget = next(
        el for el in at.button_group if getattr(el, "key", None) == "studio_preset_pills"
    )
    preset_widget.set_value("Operating Systems")
    at.run()

    assert not at.exception
    assert at.text_input("subject").value == "Operating Systems"
    assert at.text_input("topic").value == "Processes, Deadlocks & Virtual Memory"


def test_sidebar_live_engine_selector_persists_and_connection_test_states(
    monkeypatch,
) -> None:
    from llm_service import ConnectionTestResult

    db.init_db()
    monkeypatch.setenv("LLM_API_KEY", "sk-" + "configured-smoke-key-987654")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")

    probe_calls = {"count": 0, "succeed": True}

    def _fake_probe(*, client=None):
        probe_calls["count"] += 1
        if probe_calls["succeed"]:
            return ConnectionTestResult(
                ok=True,
                status="CONNECTED",
                provider_name="Groq",
                base_url="https://api.groq.com/openai/v1",
                model="llama-3.3-70b-versatile",
                latency_ms=42.0,
                message="Connected to Groq (llama-3.3-70b-versatile) in 42 ms.",
            )
        return ConnectionTestResult(
            ok=False,
            status="FAILED",
            provider_name="Groq",
            base_url="https://api.groq.com/openai/v1",
            model="llama-3.3-70b-versatile",
            latency_ms=15.0,
            message="Authentication failed for your LLM API key.",
            detail="[REDACTED]",
            troubleshooting="Verify LLM_API_KEY.",
        )

    monkeypatch.setattr("llm_service.test_llm_connection", _fake_probe)

    at = _new_app("Generate")
    at.run()
    # Passive reruns must NOT trigger external connection tests automatically.
    assert probe_calls["count"] == 0
    assert at.radio("sidebar_engine_mode").disabled is False
    assert at.radio("sidebar_engine_mode").value == "Live LLM"
    assert "LIVE LLM CONFIGURED" in "\n".join(m.value for m in at.sidebar.markdown)

    # Explicit Test Connection click succeeds.
    at.button("test_connection_btn").click()
    at.run()
    assert probe_calls["count"] == 1
    assert "LIVE LLM CONNECTED" in "\n".join(m.value for m in at.sidebar.markdown)

    # Switching engine selector to Mock Mode persists across workspace navigation.
    at.radio("sidebar_engine_mode").set_value("Mock Mode")
    at.run()
    at.button("nav_history").click()
    at.run()
    at.button("nav_generate").click()
    at.run()
    assert at.radio("sidebar_engine_mode").value == "Mock Mode"
    assert at.session_state["use_mock_mode"] is True
    assert probe_calls["count"] == 1  # No extra probe on reruns.

    # Failed Test Connection shows actionable fallback button.
    at.radio("sidebar_engine_mode").set_value("Live LLM")
    at.run()
    probe_calls["succeed"] = False
    at.button("test_connection_btn").click()
    at.run()
    assert "CONNECTION FAILED" in "\n".join(m.value for m in at.sidebar.markdown)
    at.button("continue_mock_after_test_fail_btn").click()
    at.run()
    assert at.radio("sidebar_engine_mode").value == "Mock Mode"
    assert at.session_state["use_mock_mode"] is True

