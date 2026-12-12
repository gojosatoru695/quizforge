"""Idempotent database initializer and sample data seeder for `quiz_app.db`.

Populates sample university quizzes across all 5 core subjects (both Easy and
Medium difficulty) along with 3 representative student attempts so the History,
Review, and Database Explorer views work immediately on launch.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from db import (
    get_all_attempts,
    get_all_quizzes,
    get_dashboard_stats,
    get_quiz_with_questions,
    init_db,
    save_attempt,
    save_quiz,
)
from mock_bank import generate_mock_quiz
from schemas import QuizRequest, evaluate_quiz_attempt

_SEED_QUIZ_SPECS: tuple[tuple[str, str, str, int], ...] = (
    ("Python Basics", "Core Syntax, Containers & Control Flow", "Easy", 5),
    ("Python Basics", "Closures, Mutability & Generators", "Medium", 6),
    ("SQL Fundamentals", "SELECT Queries, Joins & NULL Semantics", "Easy", 5),
    ("SQL Fundamentals", "Execution Order, Indexes & Transactions", "Medium", 6),
    ("Data Structures", "Arrays, Stacks, Queues & Binary Trees", "Easy", 5),
    ("Data Structures", "Amortized Analysis, Graphs & Heaps", "Medium", 6),
    ("Operating Systems", "Processes, Threads & Virtual Memory", "Easy", 5),
    ("Operating Systems", "Deadlocks, TLB, COW & Synchronization", "Medium", 6),
    ("LLM Fundamentals", "Tokens, Prompts, Temperature & RAG", "Easy", 5),
    ("LLM Fundamentals", "Attention Scaling, KV Cache & Schema Repair", "Medium", 6),
)


def _wrong_option_for(correct_option: str) -> str:
    """Pick a deterministic distractor letter different from correct_option."""
    for candidate in ("A", "B", "C", "D"):
        if candidate != correct_option:
            return candidate
    return "A"


def seed_database(db_path: str | Path | None = None) -> dict[str, Any]:
    """Idempotently initialize SQLite and seed sample quizzes and attempts."""
    target_path = init_db(db_path)

    existing_quizzes = get_all_quizzes(db_path=target_path)
    quiz_index: dict[tuple[str, str, str], int] = {
        (q["subject"], q["topic"], q["difficulty"]): int(q["quiz_id"])
        for q in existing_quizzes
    }

    quizzes_inserted = 0
    for subject, topic, difficulty, count in _SEED_QUIZ_SPECS:
        key = (subject, topic, difficulty)
        if key in quiz_index:
            continue
        req = QuizRequest(
            subject=subject,
            topic=topic,
            difficulty=difficulty,  # type: ignore[arg-type]
            num_questions=count,
        )
        payload = generate_mock_quiz(req)
        quiz_id = save_quiz(payload, db_path=target_path)
        quiz_index[key] = quiz_id
        quizzes_inserted += 1

    existing_attempts = get_all_attempts(db_path=target_path)
    attempt_keys: set[tuple[int, str]] = {
        (int(a["quiz_id"]), str(a["student_name"])) for a in existing_attempts
    }

    # Three realistic student attempts spanning Mastery, Proficient, and Needs Revision tiers.
    attempt_blueprints: list[tuple[tuple[str, str, str], str, str, str]] = [
        (
            ("Python Basics", "Closures, Mutability & Generators", "Medium"),
            "Aarav Sharma",
            "Focus Mode",
            "perfect",
        ),
        (
            ("SQL Fundamentals", "Execution Order, Indexes & Transactions", "Medium"),
            "Meera Nair",
            "Exam Sheet Mode",
            "one_incorrect",
        ),
        (
            ("LLM Fundamentals", "Tokens, Prompts, Temperature & RAG", "Easy"),
            "Rohan Verma",
            "Focus Mode",
            "mixed_with_unanswered",
        ),
    ]

    attempts_inserted = 0
    for quiz_key, student_name, runner_mode, pattern in attempt_blueprints:
        quiz_id = quiz_index[quiz_key]
        if (quiz_id, student_name) in attempt_keys:
            continue

        quiz_data = get_quiz_with_questions(quiz_id, db_path=target_path)
        if quiz_data is None:
            continue

        questions = quiz_data["questions"]
        selected_map: dict[int, str | None] = {}
        for idx, q in enumerate(questions):
            qid = int(q["question_id"])
            correct_opt = str(q["correct_option"])
            if pattern == "perfect":
                selected_map[qid] = correct_opt
            elif pattern == "one_incorrect":
                selected_map[qid] = _wrong_option_for(correct_opt) if idx == 1 else correct_opt
            else:
                if idx == 2:
                    selected_map[qid] = _wrong_option_for(correct_opt)
                elif idx == len(questions) - 1:
                    selected_map[qid] = None
                else:
                    selected_map[qid] = correct_opt

        evaluation = evaluate_quiz_attempt(questions, selected_map)
        answers_payload = {
            "runner_mode": runner_mode,
            "correct_count": evaluation.correct_count,
            "incorrect_count": evaluation.incorrect_count,
            "unanswered_count": evaluation.unanswered_count,
            "mastery_badge": evaluation.mastery_badge,
            "answers": [item.model_dump() for item in evaluation.answers],
        }
        save_attempt(
            quiz_id=quiz_id,
            student_name=student_name,
            score=evaluation.score,
            total_questions=evaluation.total_questions,
            percentage=evaluation.percentage,
            answers_json=answers_payload,
            db_path=target_path,
        )
        attempts_inserted += 1

    stats = get_dashboard_stats(db_path=target_path)
    return {
        "db_path": str(target_path),
        "quizzes_inserted": quizzes_inserted,
        "attempts_inserted": attempts_inserted,
        "total_quizzes": stats["total_quizzes"],
        "total_questions": stats["total_questions"],
        "total_attempts": stats["total_attempts"],
    }


def seed_if_empty(db_path: str | Path | None = None) -> dict[str, Any] | None:
    """Seed sample data automatically only when the quizzes table is empty."""
    init_db(db_path)
    stats = get_dashboard_stats(db_path=db_path)
    if stats["total_quizzes"] == 0:
        return seed_database(db_path=db_path)
    return None


if __name__ == "__main__":
    summary = seed_database()
    print(f"Database initialized at: {summary['db_path']}")
    print(
        f"Inserted: {summary['quizzes_inserted']} quizzes, "
        f"{summary['attempts_inserted']} attempts"
    )
    print(
        "Row counts -> "
        f"quizzes: {summary['total_quizzes']}, "
        f"questions: {summary['total_questions']}, "
        f"attempts: {summary['total_attempts']}"
    )
