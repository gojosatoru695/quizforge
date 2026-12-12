"""End-to-end Dual-Portal & Cross-Portal integration tests (Phases 2–5 & 8)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

import db
from mock_bank import generate_mock_quiz
from schemas import QuizRequest
from seed_db import seed_database

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_app() -> AppTest:
    return AppTest.from_file(_APP_PATH, default_timeout=20)


def _fill_valid_manual_question(
    at: AppTest,
    rev: int,
    idx: int,
    num: int,
    correct: str = "B",
) -> None:
    at.text_area(f"draft_qt_{rev}_{idx}").set_value(
        f"Manual question {num}: Which Computer Science principle governs test case {num}?"
    )
    at.text_input(f"draft_opt_a_{rev}_{idx}").set_value(f"Distractor alpha {num}")
    at.text_input(f"draft_opt_b_{rev}_{idx}").set_value(f"Verified mechanism beta {num}")
    at.text_input(f"draft_opt_c_{rev}_{idx}").set_value(f"Distractor gamma {num}")
    at.text_input(f"draft_opt_d_{rev}_{idx}").set_value(f"Distractor delta {num}")
    at.selectbox(f"draft_corr_{rev}_{idx}").set_value(correct)
    at.text_input(f"draft_exp_{rev}_{idx}").set_value(
        f"Option {correct} accurately captures the verified mechanism for item {num}."
    )


def test_role_gate_portal_switching_and_no_data_loss() -> None:
    seed_database(reset=False)
    at = _new_app()
    at.run()

    assert at.session_state["active_role"] is None
    gate_md = "\n".join(m.value for m in at.markdown)
    assert "Welcome to QuizForge AI" in gate_md
    assert "Demonstration Mode — Simulated Profiles" in gate_md

    # Enter Faculty Portal
    at.button("enter_faculty_btn").click()
    at.run()
    assert at.session_state["active_role"] == "faculty"
    assert at.session_state["active_workspace"] == "Overview"
    assert "Faculty Overview" in "\n".join(m.value for m in at.markdown)

    # Switch back to Role Gate -> Enter Student Portal
    at.button("faculty_switch_portal_btn").click()
    at.run()
    assert at.session_state["active_role"] is None
    at.button("enter_student_btn").click()
    at.run()
    assert at.session_state["active_role"] == "student"
    assert at.session_state["active_workspace"] == "Home"
    assert "Welcome back, Aarav Sharma" in "\n".join(m.value for m in at.markdown)
    assert db.table_counts()["quizzes"] == 10


def test_phase5_full_cross_portal_manual_builder_join_code_to_faculty_analytics() -> None:
    db.init_db()
    at = _new_app()
    at.run()

    # 1. Faculty enters Create Quiz -> Manual Quiz Builder
    at.button("enter_faculty_btn").click()
    at.run()
    at.button("f_nav_create").click()
    at.run()
    mode_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "builder_mode")
    mode_ctrl.set_value("Manual Quiz Builder")
    at.run()

    at.text_input("manual_subject_input").set_value("Software Engineering")
    at.text_input("manual_topic_input").set_value("Automated Verification & Testing")
    at.text_area("manual_desc_input").set_value("End-of-week manual formative assessment.")
    at.run()

    # 2. Add 4 questions and confirm validation blocks < 5 questions cleanly.
    for n in range(1, 5):
        at.button("draft_add_question_btn").click()
        at.run()
        rev = int(at.session_state["faculty_draft"]["rev"])
        _fill_valid_manual_question(at, rev, n - 1, n, correct="B")
        at.run()

    at.button("publish_quiz_btn").click()
    at.run()
    assert db.table_counts()["quizzes"] == 0
    assert "Draft Validation Failed" in "\n".join(m.value for m in at.markdown)

    # Duplicate question 4 to test duplicate/reorder controls, then make 5th unique & add 6th then delete 6th.
    rev = int(at.session_state["faculty_draft"]["rev"])
    at.button(f"draft_dup_{rev}_3").click()
    at.run()
    rev = int(at.session_state["faculty_draft"]["rev"])
    _fill_valid_manual_question(at, rev, 4, 5, correct="C")
    at.run()
    # Test Move Up and Move Down on Q5
    at.button(f"draft_up_{rev}_4").click()
    at.run()
    rev = int(at.session_state["faculty_draft"]["rev"])
    at.button(f"draft_dn_{rev}_3").click()
    at.run()

    # Preview mode renders student cards without answers
    at.toggle("builder_preview_toggle").set_value(True)
    at.run()
    assert "Quiz Preview (Student View)" in "\n".join(m.value for m in at.markdown)
    assert "✓ Key:" not in "\n".join(m.value for m in at.markdown)

    # 3. Publish -> atomic SQLite save -> receive QF-00001 join code -> open Student Preview
    at.button("publish_quiz_btn").click()
    at.run()
    assert db.table_counts()["quizzes"] == 1
    assert db.table_counts()["questions"] == 5
    pub_md = "\n".join(m.value for m in at.markdown)
    assert "QF-00001" in pub_md

    # Also test invalid vs valid Join Code explicitly in Student Portal
    at.button("faculty_switch_portal_btn").click()
    at.run()
    at.button("enter_student_btn").click()
    at.run()
    assert at.session_state["current_student"] == "Aarav Sharma"

    at.button("s_nav_assessments").click()
    at.run()

    # Invalid code rejected cleanly
    at.text_input("student_join_code_input").set_value("QF-99999")
    at.button("student_join_validate_btn").click()
    at.run()
    assert "Quiz Code Not Found" in "\n".join(m.value for m in at.markdown)

    # Valid code resolves Quiz #1 and opens Instructions
    at.text_input("student_join_code_input").set_value("QF-00001")
    at.button("student_join_validate_btn").click()
    at.run()
    assert "Assessment Verified · QF-00001" in "\n".join(m.value for m in at.markdown)
    at.button("student_join_continue_btn").click()
    at.run()
    assert at.session_state["student_stage"] == "instructions"
    assert "End-of-week manual formative assessment." in "\n".join(m.value for m in at.markdown)

    # Start quiz -> answer Q1..Q4 (3 right, 1 wrong), skip Q5 across Focus & Exam Sheet
    at.button("instructions_start_btn").click()
    at.run()
    qs = db.get_quiz_with_questions(1)["questions"]

    at.radio(f"arena_radio_aarav-sharma_1_{qs[0]['question_id']}").set_value(qs[0]["correct_option"])
    at.run()
    at.button("arena_next_btn").click()
    at.run()
    at.radio(f"arena_radio_aarav-sharma_1_{qs[1]['question_id']}").set_value(qs[1]["correct_option"])
    at.run()

    # Switch to Exam Sheet -> answer Q3 right, Q4 wrong, leave Q5 blank
    v_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "arena_view_mode")
    v_ctrl.set_value("Exam Sheet")
    at.run()
    assert at.radio(f"arena_radio_aarav-sharma_1_{qs[0]['question_id']}").value == qs[0]["correct_option"]
    at.radio(f"arena_radio_aarav-sharma_1_{qs[2]['question_id']}").set_value(qs[2]["correct_option"])
    wrong_q4 = next(o for o in ("A", "B", "C", "D") if o != qs[3]["correct_option"])
    at.radio(f"arena_radio_aarav-sharma_1_{qs[3]['question_id']}").set_value(wrong_q4)
    at.run()

    at.button("arena_submit_btn").click()
    at.run()
    at.button("arena_confirm_submit_btn").click()
    at.run()
    assert "3 / 5 correct" in "\n".join(m.value for m in at.markdown)
    attempt_id = int(at.session_state["arena_submitted_attempt_id"])

    # Switch back to Faculty Portal -> open Results & Analytics -> inspect Aarav's exact submission
    at.button("student_switch_portal_btn").click()
    at.run()
    at.button("enter_faculty_btn").click()
    at.run()
    at.button("f_nav_analytics").click()
    at.run()

    fac_md = "\n".join(m.value for m in at.markdown)
    assert "Software Engineering" in fac_md
    assert "Aarav Sharma" in fac_md
    assert at.session_state["history_attempt_select"] == attempt_id

    saved_att = db.get_attempt_details(attempt_id)
    assert saved_att is not None
    assert saved_att["score"] == 3 and saved_att["unanswered"] == 1 and saved_att["percentage"] == 60.0


def test_student_portal_privacy_and_faculty_catalog_operations() -> None:
    seed_database(reset=False)
    at = _new_app()
    at.run()
    at.button("enter_student_btn").click()
    at.run()

    # Check Student Attempt History & Progress only reflect current student's DB rows.
    at.button("s_nav_history").click()
    at.run()
    aarav_attempts = db.get_student_attempts("Aarav Sharma")
    rohan_attempts = db.get_student_attempts("Rohan Verma")
    assert len(at.selectbox("s_hist_inspect_select").options) == len(aarav_attempts)
    assert all("Rohan Verma" not in opt for opt in at.selectbox("s_hist_inspect_select").options)

    at.selectbox("student_profile_select").set_value("Rohan Verma")
    at.run()
    assert len(at.selectbox("s_hist_inspect_select").options) == len(rohan_attempts)
    assert all("Aarav Sharma" not in opt for opt in at.selectbox("s_hist_inspect_select").options)

    # Check Faculty Question Bank copy & My Quizzes Duplicate / Delete cascade safely
    at.button("student_switch_portal_btn").click()
    at.run()
    at.button("enter_faculty_btn").click()
    at.run()

    at.button("f_nav_bank").click()
    at.run()
    bank = db.get_question_bank()
    first_qid = int(bank[0]["question_id"])
    at.button(f"qbank_copy_{first_qid}").click()
    at.run()
    assert at.session_state["active_workspace"] == "Create Quiz"
    assert len(at.session_state["faculty_draft"]["questions"]) == 1

    # Duplicate Quiz #10 -> adds Quiz #11 without altering original Quiz #10; Delete Quiz #11 cascades cleanly
    at.button("f_nav_quizzes").click()
    at.run()
    at.button("myq_dup_10").click()
    at.run()
    assert db.table_counts()["quizzes"] == 11

    at.button("myq_del_11").click()
    at.run()
    at.button("myq_del_yes_11").click()
    at.run()
    assert db.table_counts()["quizzes"] == 10
