"""SQLite persistence, schema constraints, cascade, and seeding tests (`db.py` & `seed_db.py`)."""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

import db
from mock_bank import generate_mock_quiz
from schemas import QuizRequest
from seed_db import seed_database


def _create_sample_quiz(num_questions: int = 5, *, subject: str = "Python Basics") -> int:
    req = QuizRequest(subject=subject, topic="Lists and Scope", difficulty="Easy", num_questions=num_questions)
    payload, _notice = generate_mock_quiz(req, seed=77)
    return db.save_quiz(payload, {"mode": "MOCK_MODE", "model_used": "mock-bank-v2", "latency_ms": 12})


def test_tables_and_mandatory_columns_exact_schema(tmp_path: Path) -> None:
    target = tmp_path / "schema_check.db"
    db.init_db(target)

    with db.get_conn(target) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {"quizzes", "questions", "attempts", "attempt_answers", "generation_logs"}

        quizzes_cols = [row["name"] for row in conn.execute("PRAGMA table_info(quizzes)").fetchall()]
        assert quizzes_cols == ["quiz_id", "subject", "topic", "difficulty", "created_at"]

        questions_cols = [row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()]
        assert questions_cols == [
            "question_id",
            "quiz_id",
            "question_text",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
            "explanation",
        ]

        attempts_info = conn.execute("PRAGMA table_info(attempts)").fetchall()
        assert [row["name"] for row in attempts_info] == [
            "attempt_id",
            "quiz_id",
            "student_name",
            "score",
            "total_questions",
            "unanswered",
            "percentage",
            "attempted_at",
        ]
        assert attempts_info[0]["pk"] == 1
        assert attempts_info[6]["type"].upper() == "REAL"

        aa_info = conn.execute("PRAGMA table_info(attempt_answers)").fetchall()
        assert [row["name"] for row in aa_info] == [
            "attempt_id",
            "question_id",
            "selected_option",
            "is_correct",
        ]
        assert sorted(row["name"] for row in aa_info if row["pk"] > 0) == ["attempt_id", "question_id"]

        logs_info = conn.execute("PRAGMA table_info(generation_logs)").fetchall()
        assert [row["name"] for row in logs_info] == [
            "log_id",
            "quiz_id",
            "mode",
            "model_used",
            "validation_status",
            "latency_ms",
            "raw_json",
            "created_at",
        ]

        q_fks = [(row["table"], row["on_delete"]) for row in conn.execute("PRAGMA foreign_key_list(questions)").fetchall()]
        a_fks = [(row["table"], row["on_delete"]) for row in conn.execute("PRAGMA foreign_key_list(attempts)").fetchall()]
        aa_fks = sorted((row["table"], row["on_delete"]) for row in conn.execute("PRAGMA foreign_key_list(attempt_answers)").fetchall())
        log_fks = [(row["table"], row["on_delete"]) for row in conn.execute("PRAGMA foreign_key_list(generation_logs)").fetchall()]
        assert q_fks == [("quizzes", "CASCADE")]
        assert a_fks == [("quizzes", "CASCADE")]
        assert aa_fks == [("attempts", "CASCADE"), ("questions", "CASCADE")]
        assert log_fks == [("quizzes", "CASCADE")]

        indexes = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert {
            "idx_questions_quiz_id",
            "idx_attempts_quiz_id",
            "idx_attempt_answers_attempt_id",
        }.issubset(indexes)

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO quizzes (subject, topic, difficulty) VALUES ('Math', 'Calculus', 'Hard')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO questions (
                    quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation
                ) VALUES (1, 'Sample', 'A', 'B', 'C', 'D', 'E', 'Explanation text here.')
                """
            )


def test_foreign_keys_enforced_and_delete_cascades() -> None:
    quiz_id = _create_sample_quiz(5)
    quiz = db.get_quiz_with_questions(quiz_id)
    assert quiz is not None

    with db.get_conn() as conn:
        fk_status = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk_status == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO attempts (quiz_id, student_name, score, total_questions, unanswered, percentage)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (99999, "Ghost Student", 0, 5, 5, 0.0),
            )

    first_qid = quiz["questions"][0]["question_id"]
    attempt_id = db.save_attempt(quiz_id, "Aarav Sharma", {first_qid: quiz["questions"][0]["correct_option"]})
    assert db.table_counts() == {
        "quizzes": 1,
        "questions": 5,
        "attempts": 1,
        "attempt_answers": 5,
        "generation_logs": 1,
    }

    with db.get_conn() as conn:
        conn.execute("DELETE FROM quizzes WHERE quiz_id = ?", (quiz_id,))

    assert db.table_counts() == {
        "quizzes": 0,
        "questions": 0,
        "attempts": 0,
        "attempt_answers": 0,
        "generation_logs": 0,
    }
    assert db.get_attempt_details(attempt_id) is None


def test_save_quiz_atomicity_rolls_back_on_mid_save_failure() -> None:
    db.init_db()
    with db.get_conn() as conn:
        conn.execute(
            """
            CREATE TRIGGER fail_generation_log_insert
            BEFORE INSERT ON generation_logs
            BEGIN
                SELECT RAISE(ABORT, 'simulated mid-transaction failure');
            END;
            """
        )

    req = QuizRequest(subject="SQL Fundamentals", topic="Joins", difficulty="Easy", num_questions=5)
    payload, _ = generate_mock_quiz(req, seed=88)

    with pytest.raises(sqlite3.DatabaseError, match="simulated mid-transaction failure"):
        db.save_quiz(payload, {"mode": "MOCK_MODE"})

    assert db.table_counts() == {
        "quizzes": 0,
        "questions": 0,
        "attempts": 0,
        "attempt_answers": 0,
        "generation_logs": 0,
    }


def test_save_attempt_and_get_attempt_details_round_trip() -> None:
    quiz_id = _create_sample_quiz(5, subject="Operating Systems")
    quiz = db.get_quiz_with_questions(quiz_id)
    assert quiz is not None
    questions = quiz["questions"]

    answers = {
        questions[0]["question_id"]: questions[0]["correct_option"],
        questions[1]["question_id"]: questions[1]["correct_option"],
        questions[2]["question_id"]: next(
            opt for opt in ("A", "B", "C", "D") if opt != questions[2]["correct_option"]
        ),
        questions[3]["question_id"]: None,
    }
    attempt_id = db.save_attempt(quiz_id, "Meera Nair", answers)

    with db.get_conn() as conn:
        raw_answers = conn.execute(
            "SELECT question_id, selected_option, is_correct FROM attempt_answers WHERE attempt_id = ? ORDER BY question_id ASC",
            (attempt_id,),
        ).fetchall()
    assert raw_answers[3]["selected_option"] is None
    assert raw_answers[4]["selected_option"] is None
    assert raw_answers[0]["is_correct"] == 1
    assert raw_answers[2]["is_correct"] == 0

    details = db.get_attempt_details(attempt_id)
    assert details is not None
    assert details["student_name"] == "Meera Nair"
    assert details["score"] == 2
    assert details["total_questions"] == 5
    assert details["unanswered"] == 2
    assert details["percentage"] == 40.0
    assert len(details["per_question"]) == 5
    assert details["per_question"][0]["is_correct"] is True
    assert details["per_question"][2]["is_correct"] is False
    assert details["per_question"][4]["selected_option"] is None
    assert details["per_question"][0]["explanation"]


def test_dashboard_stats_and_table_preview_whitelist() -> None:
    empty_stats = db.get_dashboard_stats()
    assert empty_stats["total_attempts"] == 0
    assert empty_stats["best_subject"] == "N/A"

    quiz_id = _create_sample_quiz(5, subject="Data Structures")
    quiz = db.get_quiz_with_questions(quiz_id)
    assert quiz is not None
    all_correct = {q["question_id"]: q["correct_option"] for q in quiz["questions"]}
    db.save_attempt(quiz_id, "Rohan Verma", all_correct)

    stats = db.get_dashboard_stats()
    assert stats["total_attempts"] == 1
    assert stats["avg_percentage"] == 100.0
    assert stats["best_subject"] == "Data Structures"
    assert stats["quizzes_created"] == 1
    assert stats["total_questions"] == 5

    preview = db.get_table_preview("quizzes", limit=10)
    assert len(preview) == 1
    with pytest.raises(ValueError, match="Unsupported table"):
        db.get_table_preview("users; DROP TABLE quizzes;--")


def test_seed_database_is_idempotent() -> None:
    first = seed_database(reset=False)
    second = seed_database(reset=False)
    assert first == second
    assert first == {
        "quizzes": 10,
        "questions": 60,
        "attempts": 35,
        "attempt_answers": 207,
        "generation_logs": 10,
    }
