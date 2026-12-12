"""Tests for History & Review, Database & Validation Lab, CHECK constraints, and Seed."""

from __future__ import annotations

import html
from pathlib import Path
import re
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import db
import scoring
from seed_db import seed_database

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_app(workspace: str) -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["workspace"] = workspace
    at.session_state["_prev_workspace"] = workspace
    return at


def _plain(md_items) -> str:
    return re.sub(r"<[^>]+>", "", html.unescape("\n".join(m.value for m in md_items)))


def test_history_empty_state_actions_and_non_reset_reruns() -> None:
    db.init_db()
    at = _new_app("History & Review")
    at.run()

    assert not at.exception
    md = html.unescape("\n".join(m.value for m in at.markdown))
    assert "History & Review" in md
    assert "No Attempts Recorded Yet" in md
    assert at.button("history_take_quiz_btn").proto.label == "Go to Student Arena"
    assert at.button("history_go_generate_btn").proto.label == "Go to Generate"
    assert at.button("history_seed_btn").proto.label == "Load sample data"

    # Rerunning app multiple times never auto-seeds.
    at.run()
    at.run()
    assert db.table_counts() == {
        "quizzes": 0,
        "questions": 0,
        "attempts": 0,
        "attempt_answers": 0,
        "generation_logs": 0,
    }

    # Verify navigation buttons and Load sample data work cleanly.
    at.button("history_go_generate_btn").click()
    at.run()
    assert at.session_state["workspace"] == "Generate"

    at.button("nav_history").click()
    at.run()
    at.button("history_take_quiz_btn").click()
    at.run()
    assert at.session_state["workspace"] == "Student Arena"

    at.button("nav_history").click()
    at.run()
    at.button("history_seed_btn").click()
    at.run()
    assert db.table_counts() == {
        "quizzes": 10,
        "questions": 60,
        "attempts": 10,
        "attempt_answers": 60,
        "generation_logs": 10,
    }


def test_history_kpis_filters_attempt_details_review_filter_and_download() -> None:
    seed_database(reset=False)
    stats = db.get_dashboard_stats()
    assert stats["total_attempts"] == 10
    assert stats["quizzes_created"] == 10

    at = _new_app("History & Review")
    at.run()
    assert not at.exception
    md_initial = "\n".join(m.value for m in at.markdown)
    assert "Total Attempts" in md_initial
    assert "Average Score %" in md_initial
    assert "Best Subject" in md_initial
    assert "Quizzes Created" in md_initial

    # Filtering by student "Kabir Singh" restricts selectable attempt IDs cleanly.
    kabir_ids = [
        int(a["attempt_id"]) for a in db.get_all_attempts() if a["student_name"] == "Kabir Singh"
    ]
    assert len(kabir_ids) == 2

    at.selectbox("history_student_filter").set_value("Kabir Singh")
    at.run()
    filtered_opts = list(at.selectbox("history_attempt_select").options)
    assert len(filtered_opts) == 2
    assert all("Kabir Singh" in opt for opt in filtered_opts)
    for kid in kabir_ids:
        assert any(opt.startswith(f"#{kid} ") for opt in filtered_opts)

    # Pick Kabir's attempt #5 (quiz index 4: Data Structures Easy, 2 wrong/unanswered + 1 wrong = 2/5, 2 unanswered).
    kabir_unanswered_id = next(
        int(a["attempt_id"])
        for a in db.get_all_attempts()
        if a["student_name"] == "Kabir Singh" and int(a["unanswered"]) > 0
    )
    at.selectbox("history_attempt_select").set_value(kabir_unanswered_id)
    at.run()

    details = db.get_attempt_details(kabir_unanswered_id)
    assert details is not None
    raw_md = html.unescape("\n".join(m.value for m in at.markdown))
    plain_md = _plain(at.markdown)
    assert "Selected: Not answered" in raw_md
    for item in details["per_question"]:
        assert item["question_text"].replace("`", "") in plain_md
        assert item["explanation"].replace("`", "") in plain_md

    # Switch review filter to "Incorrect only".
    review_ctrl = next(
        el for el in at.segmented_control if getattr(el, "key", None) == "history_review_filter"
    )
    review_ctrl.set_value("Incorrect only")
    at.run()
    inc_plain = _plain(at.markdown)
    correct_items = [q for q in details["per_question"] if q["is_correct"]]
    missed_items = [q for q in details["per_question"] if not q["is_correct"]]
    assert missed_items and correct_items
    assert missed_items[0]["question_text"].replace("`", "") in inc_plain
    assert correct_items[0]["question_text"].replace("`", "") not in inc_plain

    # Verify Download review report (.md).
    dls = at.get("download_button")
    assert len(dls) == 1
    assert dls[0].proto.label == "Download review report (.md)"
    assert dls[0].proto.url.endswith(".md")
    md_report = scoring.build_review_markdown(details)
    assert "Kabir Singh" in md_report
    assert "Unanswered" in md_report
    assert details["per_question"][0]["explanation"] in md_report

    # Reset filters back to All subjects & All students restores all 10 attempts.
    at.selectbox("history_student_filter").set_value("All students")
    at.selectbox("history_subject_filter").set_value("All subjects")
    at.run()
    assert len(at.selectbox("history_attempt_select").options) == 10


def test_lab_empty_and_seeded_previews_all_fault_scenarios_and_parser_lab() -> None:
    # Empty DB renders cleanly in Lab without error.
    db.init_db()
    at_empty = _new_app("Database & Validation Lab")
    at_empty.run()
    assert not at_empty.exception
    assert "Connected ✓" in "\n".join(m.value for m in at_empty.markdown)
    assert "Empty Table: quizzes" in "\n".join(m.value for m in at_empty.markdown)

    # Seed DB and verify table preview & all 6 validation scenarios + 3 parser samples.
    seed_database(reset=False)
    at = _new_app("Database & Validation Lab")
    at.run()
    assert not at.exception
    assert set(at.selectbox("lab_table_select").options) == set(db.ALLOWED_TABLES)

    for scenario in list(at.selectbox("lab_fault_scenario").options):
        at.selectbox("lab_fault_scenario").set_value(scenario)
        at.button("lab_run_fault_btn").click()
        at.run()
        assert not at.exception
        assert "FAILED AS EXPECTED" in "\n".join(m.value for m in at.markdown), f"{scenario} failed check"

    # Good JSON sample
    at.button("lab_load_good_json_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "EXTRACTED & VALIDATED" in html.unescape("\n".join(m.value for m in at.markdown))

    # Code-fenced JSON sample
    at.button("lab_load_fenced_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "EXTRACTED & VALIDATED" in html.unescape("\n".join(m.value for m in at.markdown))

    # Broken JSON sample
    at.button("lab_load_broken_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "PARSE / SCHEMA ERROR" in html.unescape("\n".join(m.value for m in at.markdown))

    # XSS safety: pasted <script> in Parser Lab is escaped and never raw HTML.
    at.text_area("lab_parser_input").set_value('{"subject": "<script>alert(1)</script>"}')
    at.button("lab_run_parser_btn").click()
    at.run()
    rendered_raw = "\n".join(m.value for m in at.markdown)
    assert "<script>alert(1)</script>" not in rendered_raw


def test_five_table_indexes_and_sqlite_check_constraints() -> None:
    seed_database(reset=False)
    with db.get_conn() as conn:
        # Confirm foreign keys active on every fresh connection.
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

        indexes = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
        }
        assert {
            "idx_questions_quiz_id",
            "idx_attempts_quiz_id",
            "idx_attempt_answers_attempt_id",
        }.issubset(indexes)

        # CHECK constraint on quizzes.difficulty
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO quizzes (subject, topic, difficulty) VALUES ('Python', 'Lists', 'Hard')"
            )

        # CHECK constraint on questions.correct_option
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation)
                VALUES (1, 'Stem text here?', 'A', 'B', 'C', 'D', 'E', 'Long enough explanation here.')
                """
            )

        # CHECK constraint on generation_logs.mode
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO generation_logs (quiz_id, mode) VALUES (1, 'INVALID_MODE')"
            )

        # CHECK constraint on attempt_answers.selected_option and is_correct
        q_id = conn.execute("SELECT question_id FROM questions WHERE quiz_id = 1 LIMIT 1").fetchone()[0]
        a_id = conn.execute("SELECT attempt_id FROM attempts LIMIT 1").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO attempt_answers (attempt_id, question_id, selected_option, is_correct) VALUES (?, ?, 'Z', 0)",
                (a_id, q_id),
            )


def test_seed_distribution_fictional_cohort_and_idempotency() -> None:
    counts_first = seed_database(reset=False)
    counts_second = seed_database(reset=False)
    assert counts_first == counts_second
    assert counts_first == {
        "quizzes": 10,
        "questions": 60,
        "attempts": 10,
        "attempt_answers": 60,
        "generation_logs": 10,
    }

    quizzes = db.get_all_quizzes()
    assert len(quizzes) == 10
    assert {(q["subject"], q["difficulty"]) for q in quizzes} == {
        (subj, diff)
        for subj in (
            "Python Basics",
            "SQL Fundamentals",
            "Data Structures",
            "Operating Systems",
            "LLM Fundamentals",
        )
        for diff in ("Easy", "Medium")
    }

    attempts = db.get_all_attempts()
    assert 8 <= len(attempts) <= 10
    allowed_names = {"Aarav Sharma", "Meera Nair", "Rohan Verma", "Ananya Iyer", "Kabir Singh"}
    assert {a["student_name"] for a in attempts}.issubset(allowed_names)

    pcts = [float(a["percentage"]) for a in attempts]
    assert any(p >= 85.0 for p in pcts)
    assert any(65.0 <= p < 85.0 for p in pcts)
    assert any(p < 50.0 for p in pcts)
    assert any(int(a["unanswered"]) > 0 for a in attempts)
