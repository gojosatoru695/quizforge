"""End-to-end Student Arena workflow, state persistence, scoring, and DB tests."""

from __future__ import annotations

import html
from pathlib import Path
import re

from streamlit.testing.v1 import AppTest

import db
import scoring

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_app(workspace: str = "Generate") -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["workspace"] = workspace
    at.session_state["_prev_workspace"] = workspace
    return at


def _wrong_option(correct: str) -> str:
    return next(opt for opt in ("A", "B", "C", "D") if opt != correct)


def test_student_arena_empty_state_actions() -> None:
    db.init_db()
    at = _new_app("Student Arena")
    at.run()

    assert not at.exception
    assert "No Quizzes Found in Database" in "\n".join(m.value for m in at.markdown)
    assert at.button("arena_empty_studio_btn").proto.label == "Go to Generate"
    assert at.button("arena_empty_seed_btn").proto.label == "Load sample data"

    at.button("arena_empty_studio_btn").click()
    at.run()
    assert at.session_state["workspace"] == "Generate"


def test_student_arena_full_16_step_end_to_end_flow() -> None:
    db.init_db()

    # Step 1: Generate a 5-question quiz in Generate and launch into Student Arena.
    at = _new_app("Generate")
    at.run()
    at.button("generate_btn").click()
    at.run()
    assert db.table_counts()["quizzes"] == 1
    at.button("launch_quiz_btn").click()
    at.run()

    # Generate a second quiz in DB directly for cross-quiz isolation test later.
    from mock_bank import generate_mock_quiz
    from schemas import QuizRequest

    p2, _ = generate_mock_quiz(
        QuizRequest(subject="SQL Fundamentals", topic="Joins", difficulty="Easy", num_questions=5),
        seed=501,
    )
    quiz2_id = db.save_quiz(p2, {"mode": "MOCK_MODE", "model_used": "mock-bank-v2", "latency_ms": 5})
    assert quiz2_id == 2

    # Step 2: Confirm Quiz #1 is preselected in Arena Start Panel with fictional notice.
    assert at.session_state["workspace"] == "Student Arena"
    assert at.session_state["active_quiz_id"] == 1
    assert at.selectbox("arena_quiz_selector").value == 1
    start_md = "\n".join(m.value for m in at.markdown)
    assert "Student Arena" in start_md
    assert "Attempt a saved quiz and review your performance." in start_md
    assert at.text_input("arena_student_name").value == "Aarav Sharma"

    # Step 3: Begin quiz as Aarav Sharma.
    at.button("arena_begin_btn").click()
    at.run()
    assert not at.exception
    active_md_initial = "\n".join(m.value for m in at.markdown)
    assert "0 / 5 answered" in active_md_initial
    assert "✓ Correct" not in active_md_initial
    assert "Explanation:" not in active_md_initial

    quiz_data = db.get_quiz_with_questions(1)
    assert quiz_data is not None
    qs = quiz_data["questions"]

    # Deterministic choices: Q1 right, Q2 wrong, Q3 right; Q4 & Q5 left unanswered.
    c0 = qs[0]["correct_option"]
    c1 = _wrong_option(qs[1]["correct_option"])
    c2 = qs[2]["correct_option"]

    # Step 4: Answer 3 of 5 in Focus Mode.
    r0 = f"arena_radio_1_{qs[0]['question_id']}"
    r1 = f"arena_radio_1_{qs[1]['question_id']}"
    r2 = f"arena_radio_1_{qs[2]['question_id']}"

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

    # Step 5: Navigate Previous/Next and verify selections persist.
    at.button("arena_prev_btn").click()
    at.run()
    assert at.radio(r1).value == c1
    at.button("arena_prev_btn").click()
    at.run()
    assert at.radio(r0).value == c0

    # Step 6: Navigate away to another workspace and return; in-progress answers persist.
    at.button("nav_history").click()
    at.run()
    assert at.session_state["workspace"] == "History & Review"
    at.button("nav_arena").click()
    at.run()
    assert at.session_state["workspace"] == "Student Arena"
    assert at.radio(r0).value == c0
    assert "3 / 5 answered" in "\n".join(m.value for m in at.markdown)
    assert len(at.session_state["answers"][1]) == 3

    # Step 7: Switch to Exam Sheet and verify all 3 answers remain selected.
    mode_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "arena_view_mode")
    mode_ctrl.set_value("Exam Sheet")
    at.run()
    assert at.radio(r0).value == c0
    assert at.radio(r1).value == c1
    assert at.radio(r2).value == c2
    assert at.radio(f"arena_radio_1_{qs[3]['question_id']}").value is None
    assert at.radio(f"arena_radio_1_{qs[4]['question_id']}").value is None

    # Step 8: Submit triggers "2 unanswered" confirmation without persisting on first click.
    at.button("arena_submit_btn").click()
    at.run()
    assert db.table_counts()["attempts"] == 0
    assert "2 unanswered" in "\n".join(m.value for m in at.markdown)
    assert at.button("arena_confirm_submit_btn").proto.label == "Submit anyway"
    assert at.button("arena_keep_answering_btn").proto.label == "Continue answering"

    # Verify "Continue answering" dismisses confirmation cleanly, then resubmit.
    at.button("arena_keep_answering_btn").click()
    at.run()
    assert db.table_counts()["attempts"] == 0
    at.button("arena_submit_btn").click()
    at.run()

    # Step 9: Choose "Submit anyway".
    at.button("arena_confirm_submit_btn").click()
    at.run()
    assert not at.exception
    attempt_id = int(at.session_state["arena_submitted_attempt_id"])
    assert attempt_id == 1

    # Step 10: Verify 1 attempt row + 5 attempt_answers rows (2 NULL selections, accurate flags).
    with db.get_conn() as conn:
        attempt_rows = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchall()
        ans_rows = conn.execute(
            "SELECT * FROM attempt_answers WHERE attempt_id = ? ORDER BY question_id ASC",
            (attempt_id,),
        ).fetchall()
    assert len(attempt_rows) == 1
    assert len(ans_rows) == 5
    null_rows = [r for r in ans_rows if r["selected_option"] is None]
    assert len(null_rows) == 2
    assert sum(int(r["is_correct"]) for r in ans_rows) == 2
    assert ans_rows[1]["selected_option"] == c1 and ans_rows[1]["is_correct"] == 0

    # Step 11: Independent score, percentage, counts & tier verification.
    expected_score = 2
    expected_total = 5
    expected_pct = round((expected_score / expected_total) * 100.0, 1)  # 40.0
    assert attempt_rows[0]["score"] == expected_score
    assert attempt_rows[0]["unanswered"] == 2
    assert attempt_rows[0]["percentage"] == expected_pct
    res_md = "\n".join(m.value for m in at.markdown)
    assert "2 / 5 correct" in res_md
    assert "Needs Revision" in res_md
    assert "Accuracy Score" in res_md

    # Step 12: Filter "Incorrect only", then "All questions".
    def _plain(md_items) -> str:
        return re.sub(r"<[^>]+>", "", html.unescape("\n".join(m.value for m in md_items)))

    def _stem_plain(stem: str) -> str:
        return stem.replace("`", "")

    filter_ctrl = next(
        el for el in at.segmented_control if getattr(el, "key", None) == "arena_review_filter"
    )
    filter_ctrl.set_value("Incorrect only")
    at.run()
    inc_raw = html.unescape("\n".join(m.value for m in at.markdown))
    inc_plain = _plain(at.markdown)
    assert "✕ Incorrect" in inc_raw
    assert "• Unanswered" in inc_raw
    assert "Selected: Not answered" in inc_raw
    assert _stem_plain(qs[1]["question_text"]) in inc_plain
    assert _stem_plain(qs[0]["question_text"]) not in inc_plain
    assert _stem_plain(qs[2]["question_text"]) not in inc_plain

    filter_ctrl = next(
        el for el in at.segmented_control if getattr(el, "key", None) == "arena_review_filter"
    )
    filter_ctrl.set_value("All questions")
    at.run()
    all_res_raw = html.unescape("\n".join(m.value for m in at.markdown))
    all_res_plain = _plain(at.markdown)
    assert _stem_plain(qs[0]["question_text"]) in all_res_plain
    assert _stem_plain(qs[1]["question_text"]) in all_res_plain
    assert _stem_plain(qs[3]["question_text"]) in all_res_plain
    assert "✓ Correct" in all_res_raw

    # Step 13: Verify Download review report (.md) widget & Markdown export content.
    dls = at.get("download_button")
    assert len(dls) == 1
    assert dls[0].proto.label == "Download review report (.md)"
    assert dls[0].proto.url.endswith(".md")
    details = db.get_attempt_details(attempt_id)
    assert details is not None
    md_report = scoring.build_review_markdown(details)
    assert "2 / 5 (40.0%)" in md_report
    assert "Unanswered" in md_report
    assert qs[0]["explanation"] in md_report

    # Step 14: Open saved attempt in History & Review.
    at.button("arena_open_history_btn").click()
    at.run()
    assert at.session_state["workspace"] == "History & Review"
    assert at.session_state["history_attempt_select"] == attempt_id

    # Step 15: Navigate back and Retake quiz -> clears current quiz answers, preserves DB attempt.
    at.button("nav_arena").click()
    at.run()
    at.button("arena_retake_btn").click()
    at.run()
    assert at.session_state["arena_submitted_attempt_id"] is None
    assert at.session_state["answers"][1] == {}
    assert "0 / 5 answered" in "\n".join(m.value for m in at.markdown)
    assert db.table_counts()["attempts"] == 1  # Old attempt preserved.

    # Step 16: Switch quiz IDs and verify zero answer leakage.
    at.radio(r0).set_value(c0)
    at.run()
    at.button("arena_back_setup_btn").click()
    at.run()
    at.selectbox("arena_quiz_selector").set_value(quiz2_id)
    at.run()
    at.button("arena_begin_btn").click()
    at.run()
    quiz2_data = db.get_quiz_with_questions(quiz2_id)
    assert quiz2_data is not None
    assert "0 / 5 answered" in "\n".join(m.value for m in at.markdown)
    for q in quiz2_data["questions"]:
        assert at.radio(f"arena_radio_{quiz2_id}_{q['question_id']}").value is None


def test_arena_submission_db_error_shows_friendly_alert_without_false_success(monkeypatch) -> None:
    db.init_db()
    from mock_bank import generate_mock_quiz
    from schemas import QuizRequest

    p, _ = generate_mock_quiz(
        QuizRequest(subject="Python Basics", topic="Lists", difficulty="Easy", num_questions=5),
        seed=99,
    )
    qid = db.save_quiz(p, {"mode": "MOCK_MODE"})

    def _boom(*_args, **_kwargs):
        raise ValueError("Simulated persistence failure")

    monkeypatch.setattr("views.arena.db.save_attempt", _boom)

    at = _new_app("Student Arena")
    at.run()
    at.button("arena_begin_btn").click()
    at.run()
    at.button("arena_submit_btn").click()
    at.run()
    at.button("arena_confirm_submit_btn").click()
    at.run()

    assert not at.exception
    assert at.session_state["arena_submitted_attempt_id"] is None
    assert "Submission Error" in "\n".join(m.value for m in at.markdown)
    assert db.table_counts()["attempts"] == 0


def test_arena_double_submit_guard_blocks_duplicate_attempt() -> None:
    db.init_db()
    from mock_bank import generate_mock_quiz
    from schemas import QuizRequest

    p, _ = generate_mock_quiz(
        QuizRequest(subject="Python Basics", topic="Lists", difficulty="Easy", num_questions=5),
        seed=101,
    )
    qid = db.save_quiz(p, {"mode": "MOCK_MODE"})
    qs = db.get_quiz_with_questions(qid)["questions"]

    at = _new_app("Student Arena")
    at.run()
    at.button("arena_begin_btn").click()
    at.run()
    for idx, q in enumerate(qs):
        if idx > 0:
            at.button("arena_next_btn").click()
            at.run()
        at.radio(f"arena_radio_{qid}_{q['question_id']}").set_value(q["correct_option"])
        at.run()

    # Submit all 5 answered -> persists attempt #1.
    at.button("arena_submit_btn").click()
    at.run()
    first_token = at.session_state["arena_submission_token"]
    assert first_token in at.session_state["arena_completed_tokens"]
    assert db.table_counts()["attempts"] == 1

    # Simulate a second submission attempt carrying the same token / already-submitted guard.
    from views.arena import _submit_once

    import streamlit as st

    with_ctx = {
        "arena_completed_tokens": {first_token},
        "arena_submission_token": first_token,
        "arena_submitted_attempt_id": at.session_state["arena_submitted_attempt_id"],
    }
    st.session_state.update(with_ctx)
    _submit_once(qid, "Aarav Sharma", {})
    assert db.table_counts()["attempts"] == 1
