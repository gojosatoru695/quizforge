"""SQLite persistence layer (`quiz_app.db`) for quizzes, questions, and student attempts.

Every connection explicitly enables `PRAGMA foreign_keys = ON` and closes
deterministically so Windows file handles are never leaked across Streamlit
reruns or pytest temporary directories.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterator

from schemas import QuizPayload, get_mastery_badge

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "quiz_app.db"
ALLOWED_TABLES = frozenset({"quizzes", "questions", "attempts"})

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quizzes (
    quiz_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy', 'Medium')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS questions (
    question_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    question_text TEXT NOT NULL,
    option_a TEXT NOT NULL,
    option_b TEXT NOT NULL,
    option_c TEXT NOT NULL,
    option_d TEXT NOT NULL,
    correct_option TEXT NOT NULL CHECK(correct_option IN ('A', 'B', 'C', 'D')),
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    student_name TEXT NOT NULL,
    score INTEGER NOT NULL,
    total_questions INTEGER NOT NULL,
    percentage REAL NOT NULL,
    answers_json TEXT NOT NULL,
    attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_questions_quiz_id ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id ON attempts(quiz_id);
"""


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve target SQLite file path from explicit arg, env var, or default."""
    if db_path is not None:
        resolved = Path(db_path)
    else:
        env_path = os.getenv("QUIZ_DB_PATH", "").strip()
        resolved = Path(env_path) if env_path else DEFAULT_DB_PATH
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


@contextmanager
def _get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield an initialized SQLite connection with foreign keys enabled."""
    target = resolve_db_path(db_path)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> Path:
    """Create all required tables and indexes idempotently."""
    target = resolve_db_path(db_path)
    with _get_connection(target) as conn:
        conn.executescript(_SCHEMA_SQL)
    return target


def save_quiz(payload: QuizPayload | dict[str, Any], db_path: str | Path | None = None) -> int:
    """Persist a validated QuizPayload and its questions in one atomic transaction."""
    validated = (
        payload
        if isinstance(payload, QuizPayload)
        else QuizPayload.model_validate(payload)
    )
    init_db(db_path)

    with _get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO quizzes (subject, topic, difficulty)
            VALUES (?, ?, ?)
            """,
            (validated.subject, validated.topic, validated.difficulty),
        )
        quiz_id = int(cursor.lastrowid)

        question_rows = [
            (
                quiz_id,
                q.question_text,
                q.option_a,
                q.option_b,
                q.option_c,
                q.option_d,
                q.correct_option,
                q.explanation,
            )
            for q in validated.questions
        ]
        conn.executemany(
            """
            INSERT INTO questions (
                quiz_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_option,
                explanation
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            question_rows,
        )
        return quiz_id


def get_all_quizzes(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all saved quizzes (newest first) with question and attempt counts."""
    init_db(db_path)
    with _get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at,
                COUNT(DISTINCT qs.question_id) AS question_count,
                COUNT(DISTINCT a.attempt_id) AS attempt_count
            FROM quizzes AS q
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN attempts AS a ON a.quiz_id = q.quiz_id
            GROUP BY q.quiz_id
            ORDER BY q.quiz_id DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]


def get_quiz_with_questions(
    quiz_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single quiz and its ordered questions, or None if missing."""
    init_db(db_path)
    with _get_connection(db_path) as conn:
        quiz_row = conn.execute(
            """
            SELECT quiz_id, subject, topic, difficulty, created_at
            FROM quizzes
            WHERE quiz_id = ?
            """,
            (quiz_id,),
        ).fetchone()
        if quiz_row is None:
            return None

        question_rows = conn.execute(
            """
            SELECT
                question_id,
                quiz_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_option,
                explanation
            FROM questions
            WHERE quiz_id = ?
            ORDER BY question_id ASC
            """,
            (quiz_id,),
        ).fetchall()

        quiz_dict = dict(quiz_row)
        quiz_dict["questions"] = [dict(row) for row in question_rows]
        quiz_dict["question_count"] = len(quiz_dict["questions"])
        return quiz_dict


def save_attempt(
    quiz_id: int,
    student_name: str,
    score: int,
    total_questions: int,
    percentage: float,
    answers_json: str | dict[str, Any] | list[Any],
    db_path: str | Path | None = None,
) -> int:
    """Persist a graded student quiz attempt and return its attempt_id."""
    init_db(db_path)

    cleaned_name = " ".join(student_name.strip().split())
    if not cleaned_name:
        raise ValueError("student_name cannot be empty.")
    if total_questions <= 0:
        raise ValueError("total_questions must be positive.")
    if score < 0 or score > total_questions:
        raise ValueError("score must be between 0 and total_questions.")

    if isinstance(answers_json, str):
        # Validate JSON structure before storing so Review never breaks on parse.
        json.loads(answers_json)
        serialized_answers = answers_json
    else:
        serialized_answers = json.dumps(answers_json, ensure_ascii=False)

    with _get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO attempts (
                quiz_id,
                student_name,
                score,
                total_questions,
                percentage,
                answers_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                cleaned_name,
                score,
                total_questions,
                round(float(percentage), 1),
                serialized_answers,
            ),
        )
        return int(cursor.lastrowid)


def get_all_attempts(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all recorded attempts (newest first) enriched with quiz metadata."""
    init_db(db_path)
    with _get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.student_name,
                a.score,
                a.total_questions,
                a.percentage,
                a.answers_json,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            ORDER BY a.attempt_id DESC
            """
        ).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["mastery_badge"] = get_mastery_badge(float(item["percentage"]))
            results.append(item)
        return results


def _extract_answer_lookup(
    parsed_answers: Any,
) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], dict[str, Any]]:
    """Normalize answers_json into question_id lookup, order lookup, and extra meta."""
    by_question_id: dict[int, dict[str, Any]] = {}
    by_order: dict[int, dict[str, Any]] = {}
    extra_meta: dict[str, Any] = {}

    if isinstance(parsed_answers, dict) and "answers" in parsed_answers:
        extra_meta = {k: v for k, v in parsed_answers.items() if k != "answers"}
        entries = parsed_answers.get("answers", [])
    elif isinstance(parsed_answers, list):
        entries = parsed_answers
    elif isinstance(parsed_answers, dict):
        # Support flat maps like {"1": "A", "2": "C"} as a fallback.
        for key, selected in parsed_answers.items():
            try:
                num_key = int(key)
            except (TypeError, ValueError):
                continue
            record = {"selected_option": selected}
            by_question_id[num_key] = record
            by_order[num_key] = record
        return by_question_id, by_order, extra_meta
    else:
        return by_question_id, by_order, extra_meta

    for idx, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            continue
        qid = entry.get("question_id")
        q_order = entry.get("question_order", idx)
        if qid is not None:
            by_question_id[int(qid)] = entry
        if q_order is not None:
            by_order[int(q_order)] = entry

    return by_question_id, by_order, extra_meta


def get_attempt_details(
    attempt_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return full attempt breakdown, quiz context, and per-question review items."""
    init_db(db_path)
    with _get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.student_name,
                a.score,
                a.total_questions,
                a.percentage,
                a.answers_json,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.attempt_id = ?
            """,
            (attempt_id,),
        ).fetchone()
    if row is None:
        return None

    attempt_data = dict(row)
    quiz_data = get_quiz_with_questions(int(attempt_data["quiz_id"]), db_path=db_path)
    questions = quiz_data["questions"] if quiz_data else []

    parsed_answers = json.loads(attempt_data["answers_json"])
    by_qid, by_order, extra_meta = _extract_answer_lookup(parsed_answers)

    review_items: list[dict[str, Any]] = []
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0

    for idx, question in enumerate(questions, start=1):
        qid = int(question["question_id"])
        answer_entry = by_qid.get(qid) or by_order.get(idx) or {}
        selected = answer_entry.get("selected_option")
        if isinstance(selected, str):
            selected = selected.strip().upper() or None
        is_unanswered = selected is None
        is_correct = (not is_unanswered) and (selected == question["correct_option"])

        if is_unanswered:
            unanswered_count += 1
        elif is_correct:
            correct_count += 1
        else:
            incorrect_count += 1

        review_items.append(
            {
                "question_number": idx,
                "question_id": qid,
                "question_text": question["question_text"],
                "option_a": question["option_a"],
                "option_b": question["option_b"],
                "option_c": question["option_c"],
                "option_d": question["option_d"],
                "correct_option": question["correct_option"],
                "selected_option": selected,
                "is_correct": is_correct,
                "is_unanswered": is_unanswered,
                "explanation": question["explanation"],
            }
        )

    attempt_data["mastery_badge"] = get_mastery_badge(float(attempt_data["percentage"]))
    attempt_data["correct_count"] = correct_count
    attempt_data["incorrect_count"] = incorrect_count
    attempt_data["unanswered_count"] = unanswered_count
    attempt_data["runner_mode"] = extra_meta.get("runner_mode", "Focus Mode")
    attempt_data["review_items"] = review_items
    attempt_data["parsed_answers"] = parsed_answers
    return attempt_data


def get_dashboard_stats(db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute aggregate KPI metrics across quizzes, questions, and attempts."""
    init_db(db_path)
    with _get_connection(db_path) as conn:
        counts_row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM quizzes) AS total_quizzes,
                (SELECT COUNT(*) FROM questions) AS total_questions,
                (SELECT COUNT(*) FROM attempts) AS total_attempts,
                (SELECT COALESCE(ROUND(AVG(percentage), 1), 0.0) FROM attempts) AS avg_percentage,
                (SELECT COALESCE(MAX(percentage), 0.0) FROM attempts) AS best_percentage
            """
        ).fetchone()

        difficulty_rows = conn.execute(
            """
            SELECT difficulty, COUNT(*) AS count
            FROM quizzes
            GROUP BY difficulty
            """
        ).fetchall()

        subject_rows = conn.execute(
            """
            SELECT subject, COUNT(*) AS count
            FROM quizzes
            GROUP BY subject
            ORDER BY count DESC, subject ASC
            """
        ).fetchall()

        best_subject_row = conn.execute(
            """
            SELECT q.subject, ROUND(AVG(a.percentage), 1) AS avg_pct
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            GROUP BY q.subject
            ORDER BY avg_pct DESC, COUNT(*) DESC, q.subject ASC
            LIMIT 1
            """
        ).fetchone()

        return {
            "total_quizzes": int(counts_row["total_quizzes"]),
            "total_questions": int(counts_row["total_questions"]),
            "total_attempts": int(counts_row["total_attempts"]),
            "avg_percentage": float(counts_row["avg_percentage"]),
            "best_percentage": float(counts_row["best_percentage"]),
            "best_subject": best_subject_row["subject"] if best_subject_row else "N/A",
            "best_subject_avg": (
                float(best_subject_row["avg_pct"]) if best_subject_row else 0.0
            ),
            "quizzes_by_difficulty": {r["difficulty"]: int(r["count"]) for r in difficulty_rows},
            "quizzes_by_subject": {r["subject"]: int(r["count"]) for r in subject_rows},
        }


def get_table_preview(
    table_name: str,
    limit: int = 100,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return read-only rows for an allowlisted SQLite table (Database Explorer)."""
    if table_name not in ALLOWED_TABLES:
        raise ValueError(
            f"Unsupported table '{table_name}'. Allowed tables: {sorted(ALLOWED_TABLES)}."
        )
    bounded_limit = max(1, min(int(limit), 500))
    init_db(db_path)

    with _get_connection(db_path) as conn:
        # Table name is validated against the static ALLOWED_TABLES frozenset above.
        rows = conn.execute(
            f"SELECT * FROM {table_name} ORDER BY 1 DESC LIMIT ?",
            (bounded_limit,),
        ).fetchall()
        return [dict(row) for row in rows]
