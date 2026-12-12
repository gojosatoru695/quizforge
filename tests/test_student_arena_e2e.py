"""End-to-end Student Portal workflow, state persistence, scoring, and DB isolation tests."""

from __future__ import annotations

import html
from pathlib import Path
import re

from streamlit.testing.v1 import AppTest

import db
from mock_bank import generate_mock_quiz
from schemas import QuizRequest
import scoring

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_student_app(workspace: str = "Discover Quizzes", student: str = "Aarav Sharma") -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["active_role"] = "student"
    at.session_state["active_workspace"] = workspace
    at.session_state["workspace"] = workspace
    at.session_state["current_student"] = student
    return at


def _wrong_option(correct: str) -> str:
    return next(opt for opt in ("A", "B", "C", "D") if opt != correct)


def test_student_portal_empty_state_actions() -> None:
    db.init_db()
    at = _new_student_app("Discover Quizzes")
    at.run()

    assert not at.exception
    assert "No assessments are currently available." in "\n".join(m.value for m in at.markdown)
    assert at.button("discover_empty_faculty_btn").proto.label == "Switch to Faculty Portal"

    at.button("discover_empty_faculty_btn").click()
    at.run()
    assert at.session_state["active_role"] == "faculty"
    assert at.session_state["active_workspace"] == "Overview"


def test_student_portal_full_assessment_flow_and_isolation() -> None:
    db.init_db()
    p1, _ = generate_mock_quiz(
        QuizRequest(subject="Python Basics", topic="Functions & Lists", difficulty="Easy", num_questions=5),
        seed=401,
    )
    p2, _ = generate_mock_quiz(
        QuizRequest(subject="SQL Fundamentals", topic="Joins", difficulty="Easy", num_questions=5),
        seed=501,
    )
    q1_id = db.save_quiz(p1, {"mode": "MOCK_MODE", "model_used": "mock-bank-v2"})
    q2_id = db.save_quiz(p2, {"mode": "MOCK_MODE", "model_used": "mock-bank-v2"})
    assert (q1_id, q2_id) == (1, 2)

    at = _new_student_app("Discover Quizzes", student="Aarav Sharma")
    at.run()
    assert not at.exception

    # Step 1: Discover -> Assessment Instructions (must NOT reveal correct answers).
    at.button("discover_start_1").click()
    at.run()
    assert at.session_state["active_workspace"] == "My Assessments"
    assert at.session_state["student_stage"] == "instructions"
    instr_md = "\n".join(m.value for m in at.markdown)
    assert "Assessment Instructions:" in instr_md
    assert "✓ Correct" not in instr_md
    assert "Explanation:" not in instr_md

    # Step 2: Start Assessment -> Focus Mode (answer 3 of 5).
    at.button("instructions_start_btn").click()
    at.run()
    assert at.session_state["student_stage"] == "taking"

    qs = db.get_quiz_with_questions(1)["questions"]
    c0 = qs[0]["correct_option"]
    c1 = _wrong_option(qs[1]["correct_option"])
    c2 = qs[2]["correct_option"]

    r0 = f"arena_radio_aarav-sharma_1_{qs[0]['question_id']}"
    r1 = f"arena_radio_aarav-sharma_1_{qs[1]['question_id']}"
    r2 = f"arena_radio_aarav-sharma_1_{qs[2]['question_id']}"

    at.radio(r0).set_value(c0)
    at.run()
    at.button("arena_next_btn").click()
    at.run()
    at.radio(r1).set_value(c1)
    at.run()
    at.button("arena_next_btn").click()
    at.run()
    at.radio(r2).set_value(c2)
    at.run()
    assert "3 / 5 answered" in "\n".join(m.value for m in at.markdown)

    # Step 3: Navigate away to Home and return -> answers still saved.
    at.button("s_nav_home").click()
    at.run()
    at.button("s_nav_assessments").click()
    at.run()
    assert at.radio(r2).value == c2

    # Step 4: Switch to Exam Sheet -> all 3 answers remain intact.
    mode_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "arena_view_mode")
    mode_ctrl.set_value("Exam Sheet")
    at.run()
    assert at.radio(r0).value == c0
    assert at.radio(r1).value == c1
    assert at.radio(r2).value == c2
    assert at.radio(f"arena_radio_aarav-sharma_1_{qs[3]['question_id']}").value is None

    # Step 5: Unanswered confirmation -> Return to quiz -> Submit anyway.
    at.button("arena_submit_btn").click()
    at.run()
    assert db.table_counts()["attempts"] == 0
    assert "2 unanswered" in "\n".join(m.value for m in at.markdown)
    at.button("arena_keep_answering_btn").click()
    at.run()
    assert db.table_counts()["attempts"] == 0
    at.button("arena_submit_btn").click()
    at.run()
    at.button("arena_confirm_submit_btn").click()
    at.run()

    attempt_id = int(at.session_state["arena_submitted_attempt_id"])
    assert attempt_id == 1

    with db.get_conn() as conn:
        a_row = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
        aa_rows = conn.execute("SELECT * FROM attempt_answers WHERE attempt_id = ?", (attempt_id,)).fetchall()
    assert a_row["score"] == 2 and a_row["unanswered"] == 2 and a_row["percentage"] == 40.0
    assert sum(1 for r in aa_rows if r["selected_option"] is None) == 2

    res_md = "\n".join(m.value for m in at.markdown)
    assert "2 / 5 correct" in res_md
    assert "Accuracy Score" in res_md

    # Step 6: Incorrect only filter.
    def _plain(md_items) -> str:
        return re.sub(r"<[^>]+>", "", html.unescape("\n".join(m.value for m in md_items)))

    filt_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "arena_review_filter")
    filt_ctrl.set_value("Incorrect only")
    at.run()
    inc_plain = _plain(at.markdown)
    assert qs[1]["question_text"].replace("`", "") in inc_plain
    assert qs[0]["question_text"].replace("`", "") not in inc_plain

    # Step 7: Download button & Retake preserves past attempt & Quiz 2 stays clean.
    dls = at.get("download_button")
    assert len(dls) == 1
    assert dls[0].proto.url.endswith(".md")

    at.button("arena_review_filter_retake_btn").click()
    at.run()
    assert at.session_state["student_stage"] == "taking"
    assert db.table_counts()["attempts"] == 1
    assert "0 / 5 answered" in "\n".join(m.value for m in at.markdown)

    # Answer 1 question as Aarav Sharma, then switch student profile to Meera Nair -> zero leakage.
    at.radio(r0).set_value(c0)
    at.run()
    at.selectbox("student_profile_select").set_value("Meera Nair")
    at.run()
    assert at.session_state["current_student"] == "Meera Nair"
    assert at.session_state["student_stage"] == "join"

    at.button("s_nav_discover").click()
    at.run()
    at.button("discover_start_1").click()
    at.run()
    at.button("instructions_start_btn").click()
    at.run()
    assert "0 / 5 answered" in "\n".join(m.value for m in at.markdown)
    assert at.radio(f"arena_radio_meera-nair_1_{qs[0]['question_id']}").value is None


def test_student_double_submit_guard_and_db_error_safety(monkeypatch) -> None:
    db.init_db()
    p, _ = generate_mock_quiz(
        QuizRequest(subject="Python Basics", topic="Lists", difficulty="Easy", num_questions=5),
        seed=99,
    )
    qid = db.save_quiz(p, {"mode": "MOCK_MODE"})
    qs = db.get_quiz_with_questions(qid)["questions"]

    # Double submit guard via direct token check
    from views.arena import submit_attempt_once

    first_id = submit_attempt_once(qid, "Aarav Sharma", {qs[0]["question_id"]: qs[0]["correct_option"]})
    assert first_id == 1

    # Calling again while submitted/completed token exists creates zero duplicate rows.
    import streamlit as st

    st.session_state["arena_submitted_attempt_id"] = first_id
    second_id = submit_attempt_once(qid, "Aarav Sharma", {})
    assert second_id == first_id
    assert db.table_counts()["attempts"] == 1

    # Simulated DB error shows friendly alert without false success.
    monkeypatch.setattr("views.arena.db.save_attempt", lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("DB down")))
    at = _new_student_app("Discover Quizzes")
    at.run()
    at.button("discover_start_1").click()
    at.run()
    at.button("instructions_start_btn").click()
    at.run()
    at.button("arena_submit_btn").click()
    at.run()
    at.button("arena_confirm_submit_btn").click()
    at.run()
    assert not at.exception
    assert "Submission Error" in "\n".join(m.value for m in at.markdown)
