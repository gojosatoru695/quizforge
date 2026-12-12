"""SQLite persistence layer (`quiz_app.db`) for QuizForge AI.

Manages the five normalized tables (`quizzes`, `questions`, `attempts`,
`attempt_answers`, `generation_logs`) with `PRAGMA foreign_keys = ON` on every
connection, single-transaction writes, whitelisted previews, and UTC-to-local
timestamp conversion for display.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

import config
from schemas import QuizPayload
import scoring

ALLOWED_TABLES: tuple[str, ...] = (
    "quizzes",
    "questions",
    "attempts",
    "attempt_answers",
    "generation_logs",
)
_ALLOWED_TABLE_SET = frozenset(ALLOWED_TABLES)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quizzes (
    quiz_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium')),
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
    correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D')),
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    student_name TEXT NOT NULL,
    score INTEGER NOT NULL,
    total_questions INTEGER NOT NULL,
    unanswered INTEGER NOT NULL DEFAULT 0,
    percentage REAL NOT NULL,
    attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D')),
    is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1)),
    PRIMARY KEY(attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS generation_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK(mode IN ('LIVE_LLM','MOCK_MODE','SEED')),
    model_used TEXT,
    validation_status TEXT,
    latency_ms INTEGER,
    raw_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_questions_quiz_id ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id ON attempts(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempt_answers_attempt_id ON attempt_answers(attempt_id);
"""


def _resolve_target_path(db_path: str | Path | None = None) -> Path:
    path = Path(db_path) if db_path is not None else config.get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def get_conn(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with FK enforcement, committing or rolling back cleanly."""
    target = _resolve_target_path(db_path)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> Path:
    """Create all five SQLite tables and indexes idempotently."""
    target = _resolve_target_path(db_path)
    with get_conn(target) as conn:
        conn.executescript(_SCHEMA_SQL)
    return target


def to_local(ts: str | None) -> str:
    """Convert a stored UTC SQLite timestamp string to local system time for display."""
    if not ts:
        return ""
    raw = str(ts).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt_utc = datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
            return dt_utc.astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    try:
        dt_iso = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt_iso.tzinfo is None:
            dt_iso = dt_iso.replace(tzinfo=timezone.utc)
        return dt_iso.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return raw


def format_quiz_code(quiz_id: int) -> str:
    """Derive a deterministic student join code cleanly from `quiz_id`."""
    return f"QF-{int(quiz_id):05d}"


def parse_quiz_code(raw_code: str) -> int | None:
    """Parse a deterministic quiz join code (`QF-00012` or `12`) to positive quiz_id."""
    cleaned = str(raw_code or "").strip()
    if not cleaned:
        return None
    match = re.fullmatch(r"(?:QF-)?0*(\d+)", cleaned, flags=re.IGNORECASE)
    if not match:
        return None
    val = int(match.group(1))
    return val if val >= 1 else None


def _extract_description_from_raw_json(raw_json: str | None) -> str:
    """Safely extract optional assessment description stored inside raw_json metadata."""
    if not raw_json:
        return ""
    try:
        parsed = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return ""
    if isinstance(parsed, dict):
        return str(parsed.get("description") or "").strip()
    return ""


def _inject_description_json(raw_json: str, description: str) -> str:
    """Attach optional quiz description inside raw_json without changing DB DDL."""
    desc = " ".join(description.strip().split())
    if not desc:
        return raw_json
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            parsed["description"] = desc[:300]
            return json.dumps(parsed, indent=2)
    except (json.JSONDecodeError, TypeError):
        pass
    return raw_json


def _extract_generation_meta(
    payload: QuizPayload,
    meta: Any | None,
) -> tuple[str, str, str, int, str]:
    """Normalize `GenerationResult` or dict metadata into generation_logs columns."""
    if meta is None:
        return (
            "MOCK_MODE",
            "mock-bank-v2",
            "VALIDATED",
            0,
            payload.model_dump_json(indent=2),
        )
    if isinstance(meta, Mapping):
        mode = str(meta.get("mode", "MOCK_MODE"))
        model_used = str(meta.get("model_used", ""))
        validation_status = str(meta.get("validation_status", "VALIDATED"))
        latency_ms = int(round(float(meta.get("latency_ms", 0) or 0)))
        raw_json = str(meta.get("raw_json") or payload.model_dump_json(indent=2))
        desc = str(meta.get("description") or "")
        if desc:
            raw_json = _inject_description_json(raw_json, desc)
        return (mode, model_used, validation_status, latency_ms, raw_json)

    mode = str(getattr(meta, "mode", "MOCK_MODE"))
    model_used = str(getattr(meta, "model_used", ""))
    validation_status = str(getattr(meta, "validation_status", "VALIDATED"))
    latency_ms = int(round(float(getattr(meta, "latency_ms", 0) or 0)))
    raw_json = str(getattr(meta, "raw_json", "") or payload.model_dump_json(indent=2))
    return (mode, model_used, validation_status, latency_ms, raw_json)


def save_quiz(
    payload: QuizPayload | Mapping[str, Any],
    meta: Any | None = None,
    db_path: str | Path | None = None,
    *,
    description: str = "",
) -> int:
    """Persist a quiz, its questions, and its generation log in one transaction."""
    validated = payload if isinstance(payload, QuizPayload) else QuizPayload.model_validate(payload)
    mode, model_used, validation_status, latency_ms, raw_json = _extract_generation_meta(
        validated, meta
    )
    if description.strip():
        raw_json = _inject_description_json(raw_json, description)
    init_db(db_path)

    with get_conn(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO quizzes (subject, topic, difficulty)
            VALUES (?, ?, ?)
            """,
            (validated.subject, validated.topic, validated.difficulty),
        )
        quiz_id = int(cursor.lastrowid)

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
            [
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
            ],
        )

        conn.execute(
            """
            INSERT INTO generation_logs (
                quiz_id,
                mode,
                model_used,
                validation_status,
                latency_ms,
                raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (quiz_id, mode, model_used, validation_status, latency_ms, raw_json),
        )
        return quiz_id


def get_all_quizzes(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all quizzes (newest first) with counts, avg score, code, and metadata."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at,
                COUNT(DISTINCT qs.question_id) AS question_count,
                COUNT(DISTINCT a.attempt_id) AS attempt_count,
                COALESCE(ROUND(AVG(a.percentage), 1), 0.0) AS avg_percentage,
                (
                    SELECT gl.mode
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS generation_mode,
                (
                    SELECT gl.model_used
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS model_used,
                (
                    SELECT gl.validation_status
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS validation_status,
                (
                    SELECT gl.raw_json
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS latest_raw_json
            FROM quizzes AS q
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN attempts AS a ON a.quiz_id = q.quiz_id
            GROUP BY q.quiz_id
            ORDER BY q.quiz_id DESC
            """
        ).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            raw_meta = item.pop("latest_raw_json", None)
            item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
            item["description"] = _extract_description_from_raw_json(raw_meta)
            item["created_at_local"] = to_local(item.get("created_at"))
            item["avg_percentage"] = float(item.get("avg_percentage") or 0.0)
            results.append(item)
        return results


def get_quiz_with_questions(
    quiz_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return a quiz dict with ordered `questions`, `quiz_code`, and latest `generation_log`."""
    init_db(db_path)
    with get_conn(db_path) as conn:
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

        log_row = conn.execute(
            """
            SELECT log_id, mode, model_used, validation_status, latency_ms, raw_json, created_at
            FROM generation_logs
            WHERE quiz_id = ?
            ORDER BY log_id DESC
            LIMIT 1
            """,
            (quiz_id,),
        ).fetchone()

        result = dict(quiz_row)
        result["quiz_code"] = format_quiz_code(int(result["quiz_id"]))
        result["description"] = _extract_description_from_raw_json(
            log_row["raw_json"] if log_row else None
        )
        result["created_at_local"] = to_local(result.get("created_at"))
        result["questions"] = [dict(r) for r in question_rows]
        result["question_count"] = len(result["questions"])
        result["generation_log"] = dict(log_row) if log_row else None
        return result


def duplicate_quiz(quiz_id: int, db_path: str | Path | None = None) -> int:
    """Clone an existing quiz and its questions cleanly without altering the original."""
    existing = get_quiz_with_questions(quiz_id, db_path=db_path)
    if existing is None or not existing["questions"]:
        raise ValueError(f"Quiz #{quiz_id} not found or contains no questions.")

    orig_topic = str(existing["topic"]).strip()
    suffix = " (Copy)"
    new_topic = (
        orig_topic
        if orig_topic.endswith(suffix)
        else f"{orig_topic[: max(1, 100 - len(suffix))]}{suffix}"
    )

    payload = QuizPayload(
        subject=existing["subject"],
        topic=new_topic,
        difficulty=existing["difficulty"],
        questions=[
            {
                "question_text": q["question_text"],
                "option_a": q["option_a"],
                "option_b": q["option_b"],
                "option_c": q["option_c"],
                "option_d": q["option_d"],
                "correct_option": q["correct_option"],
                "explanation": q["explanation"],
            }
            for q in existing["questions"]
        ],
    )
    return save_quiz(
        payload,
        meta={
            "mode": "MOCK_MODE",
            "model_used": "faculty-duplicate",
            "validation_status": "DUPLICATED_VALIDATED",
            "latency_ms": 0,
        },
        db_path=db_path,
        description=str(existing.get("description") or ""),
    )


def delete_quiz(quiz_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a quiz by ID cleanly (cascades to questions, attempts, answers, and logs)."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM quizzes WHERE quiz_id = ?", (quiz_id,))
        return cur.rowcount > 0


def get_question_bank(
    *,
    search: str = "",
    subject: str = "",
    topic: str = "",
    difficulty: str = "",
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query stored questions across quizzes using parameterized filters (read-only)."""
    init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []

    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(qs.question_text LIKE ? OR qs.explanation LIKE ? OR q.topic LIKE ?)")
        params.extend([like, like, like])
    if subject.strip() and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject.strip())
    if topic.strip() and topic != "All topics":
        clauses.append("q.topic LIKE ?")
        params.append(f"%{topic.strip()}%")
    if difficulty.strip() and difficulty in ("Easy", "Medium"):
        clauses.append("q.difficulty = ?")
        params.append(difficulty.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                qs.question_id,
                qs.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at,
                qs.question_text,
                qs.option_a,
                qs.option_b,
                qs.option_c,
                qs.option_d,
                qs.correct_option,
                qs.explanation
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            {where_sql}
            ORDER BY qs.question_id DESC
            """,
            tuple(params),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        item["created_at_local"] = to_local(item.get("created_at"))
        results.append(item)
    return results


def save_attempt(
    quiz_id: int,
    student_name: str,
    answers: dict[int, str | None] | Mapping[int | str, str | None],
    db_path: str | Path | None = None,
) -> int:
    """Score a quiz submission via `scoring.py` and persist attempt + answer rows atomically."""
    cleaned_name = " ".join(student_name.strip().split())
    if not cleaned_name:
        raise ValueError("Student name cannot be blank.")

    init_db(db_path)
    with get_conn(db_path) as conn:
        quiz_exists = conn.execute(
            "SELECT 1 FROM quizzes WHERE quiz_id = ?",
            (quiz_id,),
        ).fetchone()
        if quiz_exists is None:
            raise ValueError(f"Unknown quiz_id: {quiz_id}.")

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
        questions = [dict(r) for r in question_rows]
        if not questions:
            raise ValueError(f"Quiz {quiz_id} has no questions to score.")

        score_result = scoring.evaluate(questions, answers)

        cursor = conn.execute(
            """
            INSERT INTO attempts (
                quiz_id,
                student_name,
                score,
                total_questions,
                unanswered,
                percentage
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                cleaned_name,
                score_result.score,
                score_result.total,
                score_result.unanswered,
                score_result.percentage,
            ),
        )
        attempt_id = int(cursor.lastrowid)

        conn.executemany(
            """
            INSERT INTO attempt_answers (
                attempt_id,
                question_id,
                selected_option,
                is_correct
            )
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    attempt_id,
                    int(row.question_id),
                    row.selected_option,
                    1 if row.is_correct else 0,
                )
                for row in score_result.per_question
                if row.question_id is not None
            ],
        )
        return attempt_id


def get_all_attempts(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all attempts (newest first) joined with quiz metadata and mastery tiers."""
    init_db(db_path)
    with get_conn(db_path) as conn:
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
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            ORDER BY a.attempt_id DESC
            """
        ).fetchall()

        attempts: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            pct = float(item["percentage"])
            item["tier"] = scoring.get_mastery_tier(pct)
            item["correct"] = int(item["score"])
            item["incorrect"] = max(
                0,
                int(item["total_questions"]) - int(item["score"]) - int(item["unanswered"]),
            )
            item["attempted_at_local"] = to_local(item.get("attempted_at"))
            item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
            attempts.append(item)
        return attempts


def get_student_attempts(
    student_name: str,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return stored attempts scoped strictly to one student name (newest first)."""
    cleaned_name = " ".join(student_name.strip().split())
    if not cleaned_name:
        return []
    init_db(db_path)
    with get_conn(db_path) as conn:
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
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.student_name = ?
            ORDER BY a.attempt_id DESC
            """,
            (cleaned_name,),
        ).fetchall()

    attempts: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        pct = float(item["percentage"])
        item["tier"] = scoring.get_mastery_tier(pct)
        item["correct"] = int(item["score"])
        item["incorrect"] = max(
            0,
            int(item["total_questions"]) - int(item["score"]) - int(item["unanswered"]),
        )
        item["attempted_at_local"] = to_local(item.get("attempted_at"))
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        attempts.append(item)
    return attempts


def get_attempt_details(
    attempt_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return full attempt, quiz context, and per-question answer breakdown."""
    init_db(db_path)
    with get_conn(db_path) as conn:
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
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.attempt_id = ?
            """,
            (attempt_id,),
        ).fetchone()
        if row is None:
            return None

        answer_rows = conn.execute(
            """
            SELECT
                qs.question_id,
                qs.question_text,
                qs.option_a,
                qs.option_b,
                qs.option_c,
                qs.option_d,
                qs.correct_option,
                qs.explanation,
                aa.selected_option,
                aa.is_correct
            FROM questions AS qs
            LEFT JOIN attempt_answers AS aa
                ON aa.question_id = qs.question_id AND aa.attempt_id = ?
            WHERE qs.quiz_id = ?
            ORDER BY qs.question_id ASC
            """,
            (attempt_id, int(row["quiz_id"])),
        ).fetchall()

    attempt = dict(row)
    pct = float(attempt["percentage"])
    per_question: list[dict[str, Any]] = []
    for idx, ans in enumerate(answer_rows, start=1):
        selected = ans["selected_option"]
        is_unanswered = selected is None
        is_correct = bool(ans["is_correct"])
        per_question.append(
            {
                "question_number": idx,
                "question_id": int(ans["question_id"]),
                "question_text": ans["question_text"],
                "option_a": ans["option_a"],
                "option_b": ans["option_b"],
                "option_c": ans["option_c"],
                "option_d": ans["option_d"],
                "selected_option": selected,
                "correct_option": ans["correct_option"],
                "is_correct": is_correct,
                "is_unanswered": is_unanswered,
                "explanation": ans["explanation"],
            }
        )

    attempt["tier"] = scoring.get_mastery_tier(pct)
    attempt["correct"] = int(attempt["score"])
    attempt["incorrect"] = max(
        0,
        int(attempt["total_questions"]) - int(attempt["score"]) - int(attempt["unanswered"]),
    )
    attempt["attempted_at_local"] = to_local(attempt.get("attempted_at"))
    attempt["quiz_code"] = format_quiz_code(int(attempt["quiz_id"]))
    attempt["per_question"] = per_question
    return attempt


def get_dashboard_stats(db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute high-level KPI metrics across quizzes, questions, and attempts."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        counts = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM attempts) AS total_attempts,
                (SELECT COALESCE(ROUND(AVG(percentage), 1), 0.0) FROM attempts) AS avg_percentage,
                (SELECT COUNT(*) FROM quizzes) AS quizzes_created,
                (SELECT COUNT(*) FROM questions) AS total_questions,
                (SELECT COALESCE(MAX(percentage), 0.0) FROM attempts) AS best_percentage,
                (SELECT COALESCE(MIN(percentage), 0.0) FROM attempts) AS lowest_percentage
            """
        ).fetchone()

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
        "total_attempts": int(counts["total_attempts"]),
        "avg_percentage": float(counts["avg_percentage"]),
        "best_subject": best_subject_row["subject"] if best_subject_row else "N/A",
        "best_subject_avg": float(best_subject_row["avg_pct"]) if best_subject_row else 0.0,
        "quizzes_created": int(counts["quizzes_created"]),
        "total_questions": int(counts["total_questions"]),
        "best_percentage": float(counts["best_percentage"]),
        "lowest_percentage": float(counts["lowest_percentage"]),
    }


def get_subject_performance(
    student_name: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Aggregate attempt counts and scores grouped by subject (optionally per student)."""
    init_db(db_path)
    params: tuple[Any, ...] = ()
    where_sql = ""
    if student_name is not None:
        cleaned = " ".join(student_name.strip().split())
        if not cleaned:
            return []
        where_sql = "WHERE a.student_name = ?"
        params = (cleaned,)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                q.subject,
                COUNT(*) AS attempt_count,
                ROUND(AVG(a.percentage), 1) AS avg_percentage,
                ROUND(MAX(a.percentage), 1) AS best_percentage,
                ROUND(MIN(a.percentage), 1) AS lowest_percentage
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            {where_sql}
            GROUP BY q.subject
            ORDER BY avg_percentage DESC, attempt_count DESC, q.subject ASC
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def get_quiz_performance_summary(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Aggregate attempt volume and score spread for every stored quiz."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                COUNT(DISTINCT qs.question_id) AS question_count,
                COUNT(DISTINCT a.attempt_id) AS attempt_count,
                COALESCE(ROUND(AVG(a.percentage), 1), 0.0) AS avg_percentage,
                COALESCE(ROUND(MAX(a.percentage), 1), 0.0) AS highest_percentage,
                COALESCE(ROUND(MIN(a.percentage), 1), 0.0) AS lowest_percentage
            FROM quizzes AS q
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN attempts AS a ON a.quiz_id = q.quiz_id
            GROUP BY q.quiz_id
            ORDER BY attempt_count DESC, q.quiz_id DESC
            """
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def get_incorrect_question_hotspots(
    *,
    subject: str | None = None,
    quiz_id: int | None = None,
    student_name: str | None = None,
    difficulty: str | None = None,
    limit: int = 12,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Aggregate missed/unanswered question counts from stored `attempt_answers`."""
    init_db(db_path)
    clauses = ["aa.is_correct = 0"]
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject)
    if quiz_id is not None:
        clauses.append("q.quiz_id = ?")
        params.append(int(quiz_id))
    if student_name and student_name != "All students":
        clauses.append("a.student_name = ?")
        params.append(student_name)
    if difficulty and difficulty in ("Easy", "Medium"):
        clauses.append("q.difficulty = ?")
        params.append(difficulty)

    where_sql = " AND ".join(clauses)
    bounded = max(1, min(int(limit), 50))
    params.append(bounded)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                qs.question_id,
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                qs.question_text,
                qs.correct_option,
                COUNT(*) AS miss_count,
                SUM(CASE WHEN aa.selected_option IS NULL THEN 1 ELSE 0 END) AS unanswered_count
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN questions AS qs ON qs.question_id = aa.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            WHERE {where_sql}
            GROUP BY qs.question_id
            ORDER BY miss_count DESC, q.quiz_id DESC, qs.question_id ASC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def get_student_summary(student_name: str, db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute summary metrics strictly for one student from stored attempts."""
    init_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    with get_conn(db_path) as conn:
        quizzes_avail = int(conn.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0])
        if not cleaned:
            return {
                "student_name": "",
                "quizzes_available": quizzes_avail,
                "completed_attempts": 0,
                "avg_percentage": 0.0,
                "best_percentage": 0.0,
                "lowest_percentage": 0.0,
                "best_subject": "N/A",
                "best_subject_avg": 0.0,
                "latest_attempt_id": None,
            }
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS completed_attempts,
                COALESCE(ROUND(AVG(percentage), 1), 0.0) AS avg_percentage,
                COALESCE(ROUND(MAX(percentage), 1), 0.0) AS best_percentage,
                COALESCE(ROUND(MIN(percentage), 1), 0.0) AS lowest_percentage,
                MAX(attempt_id) AS latest_attempt_id
            FROM attempts
            WHERE student_name = ?
            """,
            (cleaned,),
        ).fetchone()
    subj_perf = get_subject_performance(student_name=cleaned, db_path=db_path)
    best_subj = subj_perf[0] if subj_perf else None
    return {
        "student_name": cleaned,
        "quizzes_available": quizzes_avail,
        "completed_attempts": int(agg["completed_attempts"]),
        "avg_percentage": float(agg["avg_percentage"]),
        "best_percentage": float(agg["best_percentage"]),
        "lowest_percentage": float(agg["lowest_percentage"]),
        "best_subject": str(best_subj["subject"]) if best_subj else "N/A",
        "best_subject_avg": float(best_subj["avg_percentage"]) if best_subj else 0.0,
        "latest_attempt_id": int(agg["latest_attempt_id"]) if agg["latest_attempt_id"] else None,
    }


def get_student_revision_topics(
    student_name: str,
    limit: int = 8,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return topics where this specific student missed or left questions unanswered."""
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return []
    init_db(db_path)
    bounded = max(1, min(int(limit), 30))
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                COUNT(*) AS missed_questions
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.student_name = ? AND aa.is_correct = 0
            GROUP BY q.quiz_id
            ORDER BY missed_questions DESC, MAX(a.attempt_id) DESC
            LIMIT ?
            """,
            (cleaned, bounded),
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def table_counts(db_path: str | Path | None = None) -> dict[str, int]:
    """Return exact row counts for all five relational SQLite tables."""
    init_db(db_path)
    counts: dict[str, int] = {}
    with get_conn(db_path) as conn:
        for tbl in ALLOWED_TABLES:
            # Table names come strictly from the static ALLOWED_TABLES tuple.
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()
            counts[tbl] = int(row["cnt"])
    return counts


def get_table_preview(
    table: str,
    limit: int = 50,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return up to `limit` newest rows from an allowlisted SQLite table."""
    if table not in _ALLOWED_TABLE_SET:
        raise ValueError(f"Unsupported table '{table}'. Allowed: {list(ALLOWED_TABLES)}.")
    bounded = max(1, min(int(limit), 500))
    init_db(db_path)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?",
            (bounded,),
        ).fetchall()
        return [dict(r) for r in rows]


def _extract_check_clauses(ddl_text: str) -> list[str]:
    """Extract balanced `CHECK (...)` expressions from a CREATE TABLE statement."""
    clauses: list[str] = []
    for match in re.finditer(r"CHECK\s*\(", ddl_text, flags=re.IGNORECASE):
        depth = 1
        idx = match.end()
        start = idx
        while idx < len(ddl_text) and depth > 0:
            ch = ddl_text[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            idx += 1
        if depth == 0:
            clauses.append(ddl_text[start : idx - 1].strip())
    return clauses


def get_schema_info(db_path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Inspect columns, primary keys, foreign keys, and CHECK constraints for all tables."""
    init_db(db_path)
    schema: dict[str, dict[str, Any]] = {}
    with get_conn(db_path) as conn:
        for tbl in ALLOWED_TABLES:
            col_rows = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            fk_rows = conn.execute(f"PRAGMA foreign_key_list({tbl})").fetchall()
            ddl_row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                (tbl,),
            ).fetchone()
            ddl_text = str(ddl_row["sql"]) if ddl_row and ddl_row["sql"] else ""

            columns = [
                {
                    "name": c["name"],
                    "type": c["type"],
                    "notnull": bool(c["notnull"]),
                    "default": c["dflt_value"],
                    "pk": int(c["pk"]),
                }
                for c in col_rows
            ]
            primary_key = [
                c["name"]
                for c in sorted(columns, key=lambda col: col["pk"])
                if c["pk"] > 0
            ]
            foreign_keys = [
                {
                    "from": fk["from"],
                    "to_table": fk["table"],
                    "to_column": fk["to"],
                    "on_delete": fk["on_delete"],
                }
                for fk in fk_rows
            ]
            schema[tbl] = {
                "columns": columns,
                "primary_key": primary_key,
                "foreign_keys": foreign_keys,
                "checks": _extract_check_clauses(ddl_text),
                "ddl": ddl_text,
            }
    return schema
