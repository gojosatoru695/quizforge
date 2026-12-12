"""Comprehensive tests for Workspace 1 (Create a quiz / Generate Studio)."""

from __future__ import annotations

import html
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import db
import llm_service
from mock_bank import generate_mock_quiz
from schemas import QuizPayload, QuizRequest

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_studio() -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["workspace"] = "Generate"
    at.session_state["_prev_workspace"] = "Generate"
    return at


def test_studio_generates_python_basics_easy_5_and_hides_key_until_revealed() -> None:
    db.init_db()
    at = _new_studio()
    at.run()

    all_md_before = "\n".join(m.value for m in at.markdown)
    assert "Create a quiz" in all_md_before
    assert "Build a structured, validated quiz for classroom revision." in all_md_before
    assert "MOCK MODE (Demo-Safe)" in all_md_before
    assert "Ready to Build" in all_md_before

    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    assert db.table_counts()["quizzes"] == 1
    assert db.table_counts()["questions"] == 5

    all_md = "\n".join(m.value for m in at.markdown)
    assert "Pydantic v2 Validated ✓" in all_md
    assert "Saved · Quiz #1" in all_md
    assert "Model: mock-bank-v2" in all_md
    assert at.button("generate_btn").proto.type == "secondary"
    assert at.button("launch_quiz_btn").proto.type == "primary"
    assert at.toggle("faculty_answer_key").value is False
    assert "✓ Correct" not in all_md
    assert "Faculty Rationale:" not in all_md

    # Reveal Faculty answer key -> confirms no duplicate DB save occurs on rerun.
    at.toggle("faculty_answer_key").set_value(True)
    at.run()

    assert not at.exception
    revealed_md = "\n".join(m.value for m in at.markdown)
    assert "✓ Correct" in revealed_md
    assert "Faculty Rationale:" in revealed_md
    # Verify invalid submission after a valid generation does not show stale preview under error.
    at.text_input("subject").set_value("   ")
    at.button("generate_btn").click()
    at.run()
    err_md = "\n".join(m.value for m in at.markdown)
    assert "Invalid Quiz Parameters" in err_md
    assert "QUESTION 01 / 05" not in err_md
    assert db.table_counts()["quizzes"] == 1


def test_studio_operating_systems_medium_deadlocks_relevance_and_notice() -> None:
    db.init_db()
    at = _new_studio()
    at.run()

    at.text_input("subject").set_value("Operating Systems")
    at.text_input("topic").set_value("Deadlocks")
    at.session_state["difficulty"] = "Medium"
    at.session_state["_prev_difficulty"] = "Medium"
    at.slider("num_questions").set_value(5)
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    all_md = "\n".join(m.value for m in at.markdown)
    assert "deadlocks" in all_md.lower()
    saved = db.get_quiz_with_questions(1)
    assert saved is not None
    assert saved["difficulty"] == "Medium"
    assert len(saved["questions"]) == 5
    assert "deadlock" in saved["questions"][0]["question_text"].lower()


def test_studio_presets_populate_and_remain_editable_without_overwriting() -> None:
    db.init_db()
    at = _new_studio()
    at.run()

    preset_widget = next(
        el for el in at.button_group if getattr(el, "key", None) == "studio_preset_pills"
    )
    preset_widget.set_value("SQL Fundamentals")
    at.run()

    assert at.text_input("subject").value == "SQL Fundamentals"
    assert at.text_input("topic").value == "Joins, Aggregates & Constraints"

    # Edit both fields and trigger an unrelated widget rerun -> preset must NOT overwrite edits.
    at.text_input("subject").set_value("SQL Window Workshop")
    at.text_input("topic").set_value("RANK and DENSE_RANK Queries")
    at.slider("num_questions").set_value(6)
    at.run()

    assert at.text_input("subject").value == "SQL Window Workshop"
    assert at.text_input("topic").value == "RANK and DENSE_RANK Queries"

    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    saved = db.get_quiz_with_questions(1)
    assert saved is not None
    assert saved["subject"] == "SQL Window Workshop"
    assert saved["topic"] == "RANK and DENSE_RANK Queries"
    assert len(saved["questions"]) == 6


@pytest.mark.parametrize(
    ("subj", "top"),
    [
        ("   ", "Valid Topic"),
        ("Python Basics", "   "),
        ("!!!123", "Valid Topic"),
        ("Python Basics", "???456"),
        ("S" * 65, "Valid Topic"),
        ("Python Basics", "T" * 105),
        ("Python\nInject", "Valid Topic"),
        ("Python Basics", "Topic\tTab"),
    ],
)
def test_studio_rejects_invalid_inputs_and_writes_nothing(subj: str, top: str) -> None:
    db.init_db()
    before = db.table_counts()

    at = _new_studio()
    at.run()
    at.text_input("subject").set_value(subj)
    at.text_input("topic").set_value(top)
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    all_md = "\n".join(m.value for m in at.markdown)
    assert "Invalid Quiz Parameters" in all_md
    assert db.table_counts() == before


def test_studio_json_export_inspector_and_launch_hand_off() -> None:
    db.init_db()
    at = _new_studio()
    at.run()

    at.text_input("subject").set_value("Data Structures")
    at.text_input("topic").set_value("Heaps, Hashing & Graph Traversal")
    at.session_state["difficulty"] = "Medium"
    at.session_state["_prev_difficulty"] = "Medium"
    at.slider("num_questions").set_value(7)
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    dls = at.get("download_button")
    assert len(dls) == 1
    assert dls[0].proto.label == "Export JSON"
    assert dls[0].proto.url.endswith(".json")

    exported = QuizPayload.model_validate_json(at.code[0].value)
    assert exported.subject == "Data Structures"
    assert exported.topic == "Heaps, Hashing & Graph Traversal"
    assert exported.difficulty == "Medium"
    assert len(exported.questions) == 7

    schema_obj = json.loads(at.code[1].value)
    assert "properties" in schema_obj and "questions" in schema_obj["properties"]
    all_md = "\n".join(m.value for m in at.markdown)
    assert "Untrusted Model Output Notice" in all_md

    launch_btn = at.button("launch_quiz_btn")
    assert launch_btn.proto.label == "Launch this quiz"
    launch_btn.click()
    at.run()

    assert not at.exception
    assert at.session_state["workspace"] == "Student Arena"
    assert at.session_state["active_quiz_id"] == 1
    assert at.session_state["arena_quiz_selector"] == 1


def test_studio_unknown_subject_labelled_and_live_repair_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    db.init_db()
    at = _new_studio()
    at.run()

    at.text_input("subject").set_value("Quantum Computing")
    at.text_input("topic").set_value("Qubits and Entanglement")
    at.button("generate_btn").click()
    at.run()

    assert not at.exception
    assert "No curated bank for 'Quantum Computing'" in html.unescape(
        "\n".join(m.value for m in at.markdown)
    )

    # Verify Live LLM single repair path renders through Studio cleanly with zero key leaks.
    fake_secret = "sk-" + "studiolivetestsecret987654"
    monkeypatch.setenv("LLM_API_KEY", fake_secret)
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    sample_req = QuizRequest(
        subject="Python Basics",
        topic="Generators",
        difficulty="Easy",
        num_questions=5,
    )
    valid_payload, _ = generate_mock_quiz(sample_req, seed=12)
    outcomes = ['{"bad": "json"}', valid_payload.model_dump_json()]

    class _FakeCompletions:
        def create(self, **_kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=outcomes.pop(0)))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    real_generate = llm_service.generate_quiz
    monkeypatch.setattr(
        "views.studio.generate_quiz",
        lambda req, force_mock=False, seed=None: real_generate(
            req, force_mock=force_mock, seed=seed, client=fake_client
        ),
    )

    at_live = _new_studio()
    at_live.session_state["use_mock_mode"] = False
    at_live.session_state["sidebar_live_toggle"] = True
    at_live.run()
    at_live.text_input("subject").set_value("Python Basics")
    at_live.text_input("topic").set_value("Generators")
    at_live.button("generate_btn").click()
    at_live.run()

    assert not at_live.exception
    live_md = "\n".join(m.value for m in at_live.markdown)
    assert "LIVE LLM" in live_md
    assert "REPAIRED" in live_md
    assert fake_secret not in live_md
    assert fake_secret not in at_live.code[0].value
