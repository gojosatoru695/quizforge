"""Tests for Faculty Results & Analytics, Database & Validation Lab, CHECK constraints & Seed."""

from __future__ import annotations

import html
from pathlib import Path
import re
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import db
import scoring
from seed_db import FICTIONAL_SEED_STUDENTS, seed_database

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _new_faculty_app(workspace: str) -> AppTest:
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["active_role"] = "faculty"
    at.session_state["active_workspace"] = workspace
    at.session_state["workspace"] = workspace
    return at


def _plain(md_items) -> str:
    return re.sub(r"<[^>]+>", "", html.unescape("\n".join(m.value for m in md_items)))


def test_history_empty_state_actions_and_non_reset_reruns() -> None:
    db.init_db()
    at = _new_faculty_app("Results & Analytics")
    at.run()

    assert not at.exception
    md = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Results & Analytics" in md
    assert "No Attempts Recorded Yet" in md
    assert at.button("history_take_quiz_btn").proto.label == "Open Student Portal"
    assert at.button("history_go_generate_btn").proto.label == "Go to Create Quiz"
    assert at.button("history_seed_btn").proto.label == "Load sample data"

    at.run()
    at.run()
    assert db.table_counts()["quizzes"] == 0

    at.button("history_go_generate_btn").click()
    at.run()
    assert at.session_state["active_workspace"] == "Create Quiz"

    at.button("f_nav_analytics").click()
    at.run()
    at.button("history_seed_btn").click()
    at.run()
    assert db.table_counts() == {
        "quizzes": 10,
        "questions": 60,
        "attempts": 35,
        "attempt_answers": 207,
        "generation_logs": 10,
    }


def test_history_kpis_filters_attempt_details_review_filter_and_downloads() -> None:
    seed_database(reset=False)
    stats = db.get_dashboard_stats()
    assert stats["total_attempts"] == 35
    assert stats["quizzes_created"] == 10

    at = _new_faculty_app("Results & Analytics")
    at.run()
    assert not at.exception
    md_initial = "\n".join(m.value for m in at.markdown)
    assert "Total Attempts" in md_initial
    assert "Average Score" in md_initial
    assert "Highest Score" in md_initial
    assert "Lowest Score" in md_initial

    kabir_ids = [
        int(a["attempt_id"]) for a in db.get_all_attempts() if a["student_name"] == "Kabir Singh"
    ]
    assert len(kabir_ids) == 2

    at.selectbox("history_student_filter").set_value("Kabir Singh")
    at.run()
    filtered_opts = list(at.selectbox("history_attempt_select").options)
    assert len(filtered_opts) == 2
    assert all("Kabir Singh" in opt for opt in filtered_opts)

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
    assert details["per_question"][0]["explanation"].replace("`", "") in plain_md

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

    dls = at.get("download_button")
    assert len(dls) == 2  # CSV analytics + Markdown report
    assert {d.proto.url.split(".")[-1] for d in dls} == {"csv", "md"}

    at.selectbox("history_student_filter").set_value("All students")
    at.selectbox("history_subject_filter").set_value("All subjects")
    at.run()
    assert len(at.selectbox("history_attempt_select").options) == 35


def test_lab_empty_and_seeded_previews_all_fault_scenarios_and_parser_lab() -> None:
    db.init_db()
    at_empty = _new_faculty_app("Database & Validation Lab")
    at_empty.run()
    assert not at_empty.exception
    assert "Connected ✓" in "\n".join(m.value for m in at_empty.markdown)
    assert "Empty Table: quizzes" in "\n".join(m.value for m in at_empty.markdown)

    seed_database(reset=False)
    at = _new_faculty_app("Database & Validation Lab")
    at.run()
    assert not at.exception
    assert set(at.selectbox("lab_table_select").options) == set(db.ALLOWED_TABLES)

    for scenario in list(at.selectbox("lab_fault_scenario").options):
        at.selectbox("lab_fault_scenario").set_value(scenario)
        at.button("lab_run_fault_btn").click()
        at.run()
        assert not at.exception
        assert "FAILED AS EXPECTED" in "\n".join(m.value for m in at.markdown)

    at.button("lab_load_good_json_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "EXTRACTED & VALIDATED" in html.unescape("\n".join(m.value for m in at.markdown))

    at.button("lab_load_fenced_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "EXTRACTED & VALIDATED" in html.unescape("\n".join(m.value for m in at.markdown))

    at.button("lab_load_broken_btn").click()
    at.run()
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "PARSE / SCHEMA ERROR" in html.unescape("\n".join(m.value for m in at.markdown))

    at.text_area("lab_parser_input").set_value('{"subject": "<script>alert(1)</script>"}')
    at.button("lab_run_parser_btn").click()
    at.run()
    assert "<script>alert(1)</script>" not in "\n".join(m.value for m in at.markdown)


def test_five_table_indexes_and_sqlite_check_constraints() -> None:
    seed_database(reset=False)
    with db.get_conn() as conn:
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

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO quizzes (subject, topic, difficulty) VALUES ('Python', 'Lists', 'Hard')")

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation)
                VALUES (1, 'Stem text here?', 'A', 'B', 'C', 'D', 'E', 'Long enough explanation here.')
                """
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO generation_logs (quiz_id, mode) VALUES (1, 'INVALID_MODE')")


def test_seed_distribution_fictional_cohort_and_idempotency() -> None:
    counts_first = seed_database(reset=False)
    counts_second = seed_database(reset=False)
    assert counts_first == counts_second
    assert counts_first == {
        "quizzes": 10,
        "questions": 60,
        "attempts": 35,
        "attempt_answers": 207,
        "generation_logs": 10,
    }

    attempts = db.get_all_attempts()
    allowed_names = set(FICTIONAL_SEED_STUDENTS)
    present_names = {a["student_name"] for a in attempts}
    assert len(allowed_names) == 30
    assert present_names == allowed_names
    assert all(a["attempt_origin"] == "seeded_demo" for a in attempts)
    pcts = [float(a["percentage"]) for a in attempts]
    assert any(p >= 85.0 for p in pcts)
    assert any(65.0 <= p < 85.0 for p in pcts)
    assert any(p < 50.0 for p in pcts)
    assert any(int(a["unanswered"]) > 0 for a in attempts)
