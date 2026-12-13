"""Streamlit AppTest smoke tests across Role Gate, Faculty Portal, and Student Portal."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

import db
from seed_db import seed_database

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")

FACULTY_WORKSPACES: tuple[tuple[str, str], ...] = (
    ("f_nav_overview", "Overview"),
    ("f_nav_create", "Create Quiz"),
    ("f_nav_brain", "Course Brain"),
    ("f_nav_bank", "Question Bank"),
    ("f_nav_quizzes", "My Quizzes"),
    ("f_nav_assignments", "Assignments & Sessions"),
    ("f_nav_analytics", "Results & Analytics"),
    ("f_nav_radar", "Misconception Radar"),
    ("f_nav_lab", "Database & Validation Lab"),
)

STUDENT_WORKSPACES: tuple[tuple[str, str], ...] = (
    ("s_nav_home", "Home"),
    ("s_nav_discover", "Discover Quizzes"),
    ("s_nav_adaptive", "Adaptive Practice"),
    ("s_nav_daily5", "Daily 5"),
    ("s_nav_assessments", "My Assessments"),
    ("s_nav_results", "My Results"),
    ("s_nav_history", "Attempt History"),
    ("s_nav_progress", "My Progress"),
)


def _new_app(role: str | None = None, workspace: str | None = None) -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    if role is not None:
        at.session_state["active_role"] = role
    if workspace is not None:
        at.session_state["active_workspace"] = workspace
        at.session_state["workspace"] = workspace
    return at


def test_app_renders_role_gate_and_all_workspaces_on_empty_and_seeded_db() -> None:
    db.init_db()
    at_gate = _new_app(None)
    at_gate.run()
    assert not at_gate.exception
    assert "Welcome to QuizForge AI" in "\n".join(m.value for m in at_gate.markdown)

    for _btn, ws in FACULTY_WORKSPACES:
        at = _new_app("faculty", ws)
        at.run()
        assert not at.exception, f"Empty DB failed on Faculty {ws}: {at.exception}"

    for _btn, ws in STUDENT_WORKSPACES:
        at = _new_app("student", ws)
        at.run()
        assert not at.exception, f"Empty DB failed on Student {ws}: {at.exception}"

    seed_database(reset=False)
    for _btn, ws in FACULTY_WORKSPACES:
        at = _new_app("faculty", ws)
        at.run()
        assert not at.exception, f"Seeded DB failed on Faculty {ws}: {at.exception}"

    for _btn, ws in STUDENT_WORKSPACES:
        at = _new_app("student", ws)
        at.run()
        assert not at.exception, f"Seeded DB failed on Student {ws}: {at.exception}"


def test_blank_subject_shows_validation_error_and_writes_nothing() -> None:
    db.init_db()
    before_counts = db.table_counts()
    at = _new_app("faculty", "Create Quiz")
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

    monkeypatch.setattr("llm_service.generate_quiz", _fake_generate)

    at = _new_app("faculty", "Create Quiz")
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
    assert len(at.session_state["faculty_draft"]["questions"]) == 5
    assert any("MOCK MODE" in m.value for m in at.markdown)

    # Publishing explicitly persists to SQLite.
    at.button("publish_quiz_btn").click()
    at.run()
    assert not at.exception
    assert db.table_counts()["quizzes"] == 1


def test_independent_faculty_and_student_sidebar_navigation() -> None:
    seed_database(reset=False)

    # 1. Faculty sidebar exposes ONLY Faculty links and keeps active state clean.
    at_fac = _new_app("faculty", "Overview")
    at_fac.run()
    fac_btn_keys = {b.key for b in at_fac.sidebar.button}
    assert all(k in fac_btn_keys for k, _ in FACULTY_WORKSPACES)
    assert all(k not in fac_btn_keys for k, _ in STUDENT_WORKSPACES)
    assert "faculty_switch_portal_btn" in fac_btn_keys

    for btn_key, expected_ws in FACULTY_WORKSPACES[1:] + FACULTY_WORKSPACES[:1]:
        at_fac.button(btn_key).click()
        at_fac.run()
        assert not at_fac.exception
        assert at_fac.session_state["active_workspace"] == expected_ws
        assert at_fac.button(btn_key).proto.type == "primary"
        for other_key, _ in FACULTY_WORKSPACES:
            if other_key != btn_key:
                assert at_fac.button(other_key).proto.type == "secondary"

    # 2. Student sidebar exposes ONLY Student links (no DB lab, AI config, or faculty tools).
    at_stu = _new_app("student", "Home")
    at_stu.run()
    stu_btn_keys = {b.key for b in at_stu.sidebar.button}
    assert all(k in stu_btn_keys for k, _ in STUDENT_WORKSPACES)
    assert all(k not in stu_btn_keys for k, _ in FACULTY_WORKSPACES)
    assert "test_connection_btn" not in stu_btn_keys
    assert "seed_btn" not in stu_btn_keys

    for btn_key, expected_ws in STUDENT_WORKSPACES[1:] + STUDENT_WORKSPACES[:1]:
        at_stu.button(btn_key).click()
        at_stu.run()
        assert not at_stu.exception
        assert at_stu.session_state["active_workspace"] == expected_ws
        assert at_stu.button(btn_key).proto.type == "primary"


def test_studio_preset_pills_and_disabled_live_selector_without_api_key() -> None:
    db.init_db()
    at = _new_app("faculty", "Create Quiz")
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

    at = _new_app("faculty", "Create Quiz")
    at.run()
    assert probe_calls["count"] == 0
    assert at.radio("sidebar_engine_mode").disabled is False
    assert at.radio("sidebar_engine_mode").value == "Live LLM"
    assert "LIVE LLM CONFIGURED" in "\n".join(m.value for m in at.sidebar.markdown)

    at.button("test_connection_btn").click()
    at.run()
    assert probe_calls["count"] == 1
    assert "LIVE LLM CONNECTED" in "\n".join(m.value for m in at.sidebar.markdown)

    at.radio("sidebar_engine_mode").set_value("Mock Mode")
    at.run()
    at.button("f_nav_analytics").click()
    at.run()
    at.button("f_nav_create").click()
    at.run()
    assert at.radio("sidebar_engine_mode").value == "Mock Mode"
    assert at.session_state["use_mock_mode"] is True
    assert probe_calls["count"] == 1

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
