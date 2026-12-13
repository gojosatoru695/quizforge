"""Idempotent SQLite initializer and deterministic sample data seeder.

Seeds 10 university quizzes across all five core subjects (`Easy` & `Medium`)
via `mock_bank.generate_mock_quiz` with fixed seeds (`mode="SEED"`) and 10
student attempts spanning Mastery (100%), Proficient (~71%), Needs Revision
(<50%), and unanswered-question edge cases.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import db
from mock_bank import generate_mock_quiz
from schemas import QuizRequest

# (subject, topic, difficulty, num_questions, seed)
_SEED_QUIZ_SPECS: tuple[tuple[str, str, str, int, int], ...] = (
    ("Python Basics", "Variables, Lists & Control Flow", "Easy", 5, 101),
    ("Python Basics", "Scope, Mutability & Exceptions", "Medium", 7, 102),
    ("SQL Fundamentals", "SELECT, Joins & NULL Handling", "Easy", 5, 103),
    ("SQL Fundamentals", "Normalisation, Indexes & ACID", "Medium", 7, 104),
    ("Data Structures", "Stacks, Queues & Binary Trees", "Easy", 5, 105),
    ("Data Structures", "Heaps, Hashing & Graph Traversal", "Medium", 7, 106),
    ("Operating Systems", "Processes, Paging & System Calls", "Easy", 5, 107),
    ("Operating Systems", "Deadlocks, TLB & Synchronisation", "Medium", 7, 108),
    ("LLM Fundamentals", "Tokens, Embeddings & Prompting", "Easy", 5, 109),
    ("LLM Fundamentals", "Attention, RAG & Structured Output", "Medium", 7, 110),
)

# (quiz_index 0..9, student_name, wrong_indices, unanswered_indices)
_SEED_ATTEMPT_SPECS: tuple[tuple[int, str, tuple[int, ...], tuple[int, ...]], ...] = (
    (0, "Aarav Sharma", (), ()),              # 5/5 = 100.0% (Mastery)
    (1, "Meera Nair", (1, 4), ()),            # 5/7 = 71.4% (Proficient)
    (2, "Rohan Verma", (0, 2, 4), ()),        # 2/5 = 40.0% (Needs Revision)
    (3, "Ananya Iyer", (), ()),               # 7/7 = 100.0% (Mastery)
    (4, "Kabir Singh", (1,), (3, 4)),         # 2/5 = 40.0% with 2 unanswered
    (5, "Aarav Sharma", (2, 5), ()),          # 5/7 = 71.4% (Proficient)
    (6, "Meera Nair", (), ()),                # 5/5 = 100.0% (Mastery)
    (7, "Rohan Verma", (0, 2, 4), (6,)),      # 3/7 = 42.9% with 1 unanswered
    (8, "Ananya Iyer", (1, 3, 4), ()),        # 2/5 = 40.0% (Needs Revision)
    (9, "Kabir Singh", (0, 6), ()),           # 5/7 = 71.4% (Proficient)
)


def _wrong_choice(correct_option: str) -> str:
    """Pick a deterministic wrong option letter distinct from `correct_option`."""
    for candidate in ("A", "B", "C", "D"):
        if candidate != correct_option:
            return candidate
    return "A"


def _drop_all_tables(db_path: str | Path | None = None) -> None:
    """Drop all application tables cleanly when resetting the database."""
    with db.get_conn(db_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = OFF;
            DROP TRIGGER IF EXISTS source_chunks_au;
            DROP TRIGGER IF EXISTS source_chunks_ad;
            DROP TRIGGER IF EXISTS source_chunks_ai;
            DROP TABLE IF EXISTS source_chunks_fts;
            DROP TABLE IF EXISTS attempt_question_diagnostics;
            DROP TABLE IF EXISTS quiz_settings;
            DROP TABLE IF EXISTS question_receipt_events;
            DROP TABLE IF EXISTS question_audits;
            DROP TABLE IF EXISTS question_evidence;
            DROP TABLE IF EXISTS question_intelligence;
            DROP TABLE IF EXISTS quiz_workflow;
            DROP TABLE IF EXISTS chunk_embeddings;
            DROP TABLE IF EXISTS source_chunks;
            DROP TABLE IF EXISTS source_documents;
            DROP TABLE IF EXISTS generation_logs;
            DROP TABLE IF EXISTS attempt_answers;
            DROP TABLE IF EXISTS attempts;
            DROP TABLE IF EXISTS questions;
            DROP TABLE IF EXISTS quizzes;
            PRAGMA foreign_keys = ON;
            """
        )


def seed_database(
    reset: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, int]:
    """Initialize SQLite and idempotently seed 10 quizzes and 10 student attempts."""
    if reset:
        _drop_all_tables(db_path)

    target = db.init_course_brain_db(db_path)["db_path"]
    existing_quizzes = db.get_all_quizzes(db_path=target)
    quiz_lookup: dict[tuple[str, str, str], int] = {
        (q["subject"], q["topic"], q["difficulty"]): int(q["quiz_id"])
        for q in existing_quizzes
    }

    seeded_quiz_ids: list[int] = []
    for subject, topic, difficulty, count, seed_val in _SEED_QUIZ_SPECS:
        key = (subject, topic, difficulty)
        if key in quiz_lookup:
            seeded_quiz_ids.append(quiz_lookup[key])
            continue

        req = QuizRequest(
            subject=subject,
            topic=topic,
            difficulty=difficulty,  # type: ignore[arg-type]
            num_questions=count,
        )
        payload, _notice = generate_mock_quiz(req, seed=seed_val)
        quiz_id = db.save_quiz(
            payload,
            meta={
                "mode": "SEED",
                "model_used": "mock-bank-seed",
                "validation_status": "SEED_VALIDATED",
                "latency_ms": 0,
                "raw_json": payload.model_dump_json(indent=2),
            },
            db_path=target,
        )
        quiz_lookup[key] = quiz_id
        seeded_quiz_ids.append(quiz_id)

    existing_attempts = db.get_all_attempts(db_path=target)
    existing_attempt_keys = {
        (int(a["quiz_id"]), str(a["student_name"])) for a in existing_attempts
    }

    for quiz_idx, student_name, wrong_idxs, unanswered_idxs in _SEED_ATTEMPT_SPECS:
        quiz_id = seeded_quiz_ids[quiz_idx]
        if (quiz_id, student_name) in existing_attempt_keys:
            continue

        quiz_data = db.get_quiz_with_questions(quiz_id, db_path=target)
        if quiz_data is None:
            continue

        answers: dict[int, str | None] = {}
        wrong_set = set(wrong_idxs)
        unanswered_set = set(unanswered_idxs)

        for q_idx, question in enumerate(quiz_data["questions"]):
            qid = int(question["question_id"])
            correct_opt = str(question["correct_option"])
            if q_idx in unanswered_set:
                answers[qid] = None
            elif q_idx in wrong_set:
                answers[qid] = _wrong_choice(correct_opt)
            else:
                answers[qid] = correct_opt

        db.save_attempt(quiz_id, student_name, answers, db_path=target)

    return db.table_counts(db_path=target)


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Initialize and seed QuizForge AI SQLite database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before seeding sample data.",
    )
    return parser


def main() -> None:
    args = _build_cli_parser().parse_args()
    counts = seed_database(reset=args.reset)
    print(f"Database ready at: {db._resolve_target_path()}")
    for tbl, cnt in counts.items():
        print(f"  {tbl}: {cnt}")


if __name__ == "__main__":
    main()
