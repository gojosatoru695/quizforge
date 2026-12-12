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

    live_toggle = at.toggle("sidebar_live_toggle_disabled")
    assert live_toggle.disabled is True
    assert live_toggle.value is False
    assert any(exp.label == "Demo & engine controls" for exp in at.expander)

    preset_widget = next(
        el for el in at.button_group if getattr(el, "key", None) == "studio_preset_pills"
    )
    preset_widget.set_value("Operating Systems")
    at.run()

    assert not at.exception
    assert at.text_input("subject").value == "Operating Systems"
    assert at.text_input("topic").value == "Processes, Deadlocks & Virtual Memory"

