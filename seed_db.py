"""Idempotent SQLite initializer and deterministic 30-student cohort demo seeder.

Seeds:
  - 10 university quizzes across all five core subjects (`Easy` & `Medium`) with fixed seeds (`mode="SEED"`),
  - verified option-level distractor misconceptions (`question_misconceptions`), and
  - 35 deterministic submissions across 30 clearly marked fictional student profiles
    (the 5 core personas plus 25 cohort profiles) with varied confidence levels,
    focus times, hint rungs, and distractor choices — marked `attempt_origin='seeded_demo'`
    so Misconception Radar works immediately while preserving distinction from live demos.

Never clears or overwrites existing quizzes/attempts on app startup or normal `--seed`;
`--reset` requires explicit confirmation (`--yes` or typing `RESET`).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import random
from typing import Any

import db
from mock_bank import generate_mock_quiz
from schemas import QuizRequest
from services.misconception_service import propose_distractor_misconceptions_for_question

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

CORE_SAMPLE_STUDENTS: tuple[str, ...] = (
    "Aarav Sharma",
    "Meera Nair",
    "Rohan Verma",
    "Ananya Iyer",
    "Kabir Singh",
)

EXTENDED_COHORT_STUDENTS: tuple[str, ...] = (
    "Priya Kulkarni",
    "Vikram Deshmukh",
    "Neha Joshi",
    "Arjun Malhotra",
    "Diya Chatterjee",
    "Siddharth Menon",
    "Kavya Reddy",
    "Ishaan Patel",
    "Nandini Bhatia",
    "Aditya Krishnan",
    "Tanya Kapoor",
    "Harshvardhan Rao",
    "Sanya Banerjee",
    "Pranav Kulkarni",
    "Rhea Sengupta",
    "Yashwant Chauhan",
    "Aditi Deshpande",
    "Nikhil Subramanian",
    "Shruti Gokhale",
    "Devansh Tiwari",
    "Pooja Saxena",
    "Manav Bhat",
    "Zoya Siddiqui",
    "Karanveer Gill",
    "Tanvi Bhardwaj",
)

FICTIONAL_SEED_STUDENTS: tuple[str, ...] = CORE_SAMPLE_STUDENTS + EXTENDED_COHORT_STUDENTS

# Preserve exact baseline 10 submissions for the 5 primary personas:
# (quiz_index 0..9, student_name, wrong_indices, unanswered_indices, conf_profile)
_BASELINE_ATTEMPT_SPECS: tuple[tuple[int, str, tuple[int, ...], tuple[int, ...], str], ...] = (
    (0, "Aarav Sharma", (), (), "confident"),              # 5/5 = 100.0% (Mastery)
    (1, "Meera Nair", (1, 4), (), "confident_wrong"),      # 5/7 = 71.4% (Proficient)
    (2, "Rohan Verma", (0, 2, 4), (), "high_miscon"),      # 2/5 = 40.0% (Needs Revision)
    (3, "Ananya Iyer", (), (), "confident"),               # 7/7 = 100.0% (Mastery)
    (4, "Kabir Singh", (1,), (3, 4), "mixed_guess"),       # 2/5 = 40.0% with 2 unanswered
    (5, "Aarav Sharma", (2, 5), (), "confident_wrong"),    # 5/7 = 71.4% (Proficient)
    (6, "Meera Nair", (), (), "confident"),                # 5/5 = 100.0% (Mastery)
    (7, "Rohan Verma", (0, 2, 4), (6,), "high_miscon"),    # 3/7 = 42.9% with 1 unanswered
    (8, "Ananya Iyer", (1, 3, 4), (), "mixed_guess"),      # 2/5 = 40.0% (Needs Revision)
    (9, "Kabir Singh", (0, 6), (), "confident_wrong"),     # 5/7 = 71.4% (Proficient)
)

# 25 extended cohort submissions across quizzes 0..9 (1 per extended student -> 30 unique students total)
_EXTENDED_ATTEMPT_SPECS: tuple[tuple[int, str, tuple[int, ...], tuple[int, ...], str], ...] = (
    (0, "Priya Kulkarni", (1, 3), (), "high_miscon"),
    (1, "Vikram Deshmukh", (0, 2, 5), (), "confident_wrong"),
    (2, "Neha Joshi", (1, 3), (), "high_miscon"),
    (3, "Arjun Malhotra", (0, 3, 4), (), "high_miscon"),
    (4, "Diya Chatterjee", (0, 2), (), "mixed_guess"),
    (5, "Siddharth Menon", (1, 4), (), "confident_wrong"),
    (6, "Kavya Reddy", (0, 2, 3), (), "high_miscon"),
    (7, "Ishaan Patel", (1, 2, 4, 5), (), "high_miscon"),
    (8, "Nandini Bhatia", (0, 2), (), "confident_wrong"),
    (9, "Aditya Krishnan", (1, 3, 5), (), "high_miscon"),
    (0, "Tanya Kapoor", (), (), "lucky_guess_mix"),
    (1, "Harshvardhan Rao", (1, 3, 6), (), "high_miscon"),
    (2, "Sanya Banerjee", (0, 4), (), "confident_wrong"),
    (3, "Pranav Kulkarni", (2, 5), (), "mixed_guess"),
    (4, "Rhea Sengupta", (1, 4), (), "high_miscon"),
    (5, "Yashwant Chauhan", (0, 2, 3, 6), (), "high_miscon"),
    (6, "Aditi Deshpande", (1, 4), (), "confident_wrong"),
    (7, "Nikhil Subramanian", (0, 3, 4), (), "high_miscon"),
    (8, "Shruti Gokhale", (1, 4), (), "mixed_guess"),
    (9, "Devansh Tiwari", (0, 2, 4), (), "high_miscon"),
    (0, "Pooja Saxena", (2, 4), (), "confident_wrong"),
    (2, "Manav Bhat", (1, 2, 4), (), "high_miscon"),
    (4, "Zoya Siddiqui", (0, 3), (), "confident_wrong"),
    (6, "Karanveer Gill", (2, 3), (), "high_miscon"),
    (7, "Tanvi Bhardwaj", (0, 2, 5), (), "confident_wrong"),
)


def _wrong_choice(correct_option: str, offset: int = 0) -> str:
    """Pick a deterministic wrong option letter distinct from `correct_option`."""
    wrongs = [candidate for candidate in ("A", "B", "C", "D") if candidate != correct_option]
    return wrongs[offset % len(wrongs)]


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
            DROP TABLE IF EXISTS galaxy_coverage_events;
            DROP TABLE IF EXISTS question_repair_proposals;
            DROP TABLE IF EXISTS question_item_stats;
            DROP TABLE IF EXISTS adaptive_session_items;
            DROP TABLE IF EXISTS adaptive_sessions;
            DROP TABLE IF EXISTS student_review_schedule;
            DROP TABLE IF EXISTS student_concept_mastery;
            DROP TABLE IF EXISTS attempt_origin;
            DROP TABLE IF EXISTS question_misconceptions;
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


def _build_seed_diagnostics(
    questions: list[dict[str, Any]],
    answers: dict[int, str | None],
    profile: str,
    seed_num: int,
) -> dict[int, dict[str, Any]]:
    """Build deterministic confidence, focus-time, and hint-rung telemetry for one seeded attempt."""
    rng = random.Random(seed_num)
    diag: dict[int, dict[str, Any]] = {}
    for q_idx, q in enumerate(questions):
        qid = int(q["question_id"])
        sel = answers.get(qid)
        corr = str(q["correct_option"])
        if sel is None:
            diag[qid] = {"confidence": None, "time_seconds": round(rng.uniform(3.0, 7.5), 1), "hint_level": 0}
            continue

        is_right = sel == corr
        if profile == "confident":
            conf = "certain" if q_idx % 2 == 0 else "sure"
            t_sec = rng.uniform(11.0, 24.0)
            hint_lvl = 0
        elif profile == "high_miscon":
            conf = ("certain" if q_idx % 2 == 0 else "sure") if not is_right else "sure"
            t_sec = rng.uniform(14.0, 32.0)
            hint_lvl = 1 if (is_right and q_idx % 3 == 0) else 0
        elif profile == "confident_wrong":
            conf = "sure" if not is_right else ("certain" if q_idx % 2 == 0 else "sure")
            t_sec = rng.uniform(12.0, 29.0)
            hint_lvl = 2 if (not is_right and q_idx % 4 == 0) else 0
        elif profile == "lucky_guess_mix":
            conf = "guess" if q_idx % 2 == 0 else "sure"
            t_sec = rng.uniform(8.0, 22.0)
            hint_lvl = 1 if q_idx == 2 else 0
        else:  # mixed_guess
            conf = "guess" if not is_right else ("guess" if q_idx == 0 else "sure")
            t_sec = rng.uniform(4.5, 25.0)
            hint_lvl = 1 if (not is_right and q_idx % 2 == 1) else 0

        diag[qid] = {
            "confidence": conf,
            "time_seconds": round(t_sec, 1),
            "hint_level": hint_lvl,
        }
    return diag


def seed_database(
    reset: bool = False,
    db_path: str | Path | None = None,
    *,
    confirm_reset: bool = False,
) -> dict[str, int]:
    """Initialize SQLite and idempotently seed 10 quizzes, distractor metadata, and 35 cohort attempts.

    Never deletes live data on rerun. Passing `reset=True` requires explicit `confirm_reset=True`.
    """
    if reset:
        if not confirm_reset:
            raise ValueError(
                "Destructive reset aborted: explicit confirmation is required (`confirm_reset=True` / `--yes`)."
            )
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
            qid_val = quiz_lookup[key]
            seeded_quiz_ids.append(qid_val)
            # Backfill distractor misconceptions safely if missing on an existing DB
            q_full = db.get_quiz_with_questions(qid_val, db_path=target, published_only=False)
            if q_full:
                qids = [int(qq["question_id"]) for qq in q_full["questions"]]
                existing_misc = db.get_misconceptions_for_questions(qids, db_path=target)
                for qq in q_full["questions"]:
                    qq_id = int(qq["question_id"])
                    if qq_id not in existing_misc:
                        misc_rows = propose_distractor_misconceptions_for_question(
                            qq,
                            subject=subject,
                            topic=topic,
                            use_live=False,
                        )
                        db.save_question_misconceptions(qq_id, misc_rows, db_path=target)
            continue

        req = QuizRequest(
            subject=subject,
            topic=topic,
            difficulty=difficulty,  # type: ignore[arg-type]
            num_questions=count,
        )
        payload, _notice = generate_mock_quiz(req, seed=seed_val)
        intel_items = [
            {
                "concept": topic,
                "bloom_level": "Apply" if difficulty == "Medium" else "Understand",
                "distractor_misconceptions": propose_distractor_misconceptions_for_question(
                    q_item.model_dump(),
                    subject=subject,
                    topic=topic,
                    use_live=False,
                ),
            }
            for q_item in payload.questions
        ]
        quiz_id = db.save_quiz(
            payload,
            meta={
                "mode": "SEED",
                "model_used": "mock-bank-seed",
                "validation_status": "SEED_VALIDATED",
                "latency_ms": 0,
                "raw_json": payload.model_dump_json(indent=2),
            },
            intelligence_items=intel_items,
            db_path=target,
        )
        quiz_lookup[key] = quiz_id
        seeded_quiz_ids.append(quiz_id)

    existing_attempts = db.get_all_attempts(db_path=target)
    existing_attempt_map: dict[tuple[int, str], int] = {
        (int(a["quiz_id"]), str(a["student_name"])): int(a["attempt_id"])
        for a in existing_attempts
    }

    all_attempt_specs = _BASELINE_ATTEMPT_SPECS + _EXTENDED_ATTEMPT_SPECS
    for spec_idx, (quiz_idx, student_name, wrong_idxs, unanswered_idxs, profile) in enumerate(all_attempt_specs):
        quiz_id = seeded_quiz_ids[quiz_idx]
        if (quiz_id, student_name) in existing_attempt_map:
            aid_existing = existing_attempt_map[(quiz_id, student_name)]
            with db.get_conn(target) as conn:
                conn.execute(
                    """
                    INSERT INTO attempt_origin (attempt_id, origin, seed_profile)
                    VALUES (?, 'seeded_demo', 'fictional_cohort_v4')
                    ON CONFLICT(attempt_id) DO UPDATE SET origin = 'seeded_demo'
                    """,
                    (aid_existing,),
                )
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
                answers[qid] = _wrong_choice(correct_opt, offset=(spec_idx + q_idx) % 3)
            else:
                answers[qid] = correct_opt

        diag_payload = _build_seed_diagnostics(
            quiz_data["questions"],
            answers,
            profile,
            seed_num=5000 + spec_idx,
        )
        db.save_attempt(
            quiz_id,
            student_name,
            answers,
            db_path=target,
            diagnostics=diag_payload,
            attempt_origin="seeded_demo",
            seed_profile="fictional_cohort_v4",
        )

    return db.table_counts(db_path=target)


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Initialize and seed QuizForge AI SQLite database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before seeding sample data (requires confirmation).",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Confirm destructive --reset non-interactively.",
    )
    return parser


def main() -> None:
    args = _build_cli_parser().parse_args()
    confirm = bool(args.yes)
    if args.reset and not confirm:
        resp = input("Type RESET to confirm dropping all QuizForge tables and re-seeding: ").strip()
        if resp != "RESET":
            print("Reset aborted. No database changes made.")
            return
        confirm = True
    counts = seed_database(reset=args.reset, confirm_reset=confirm)
    print(f"Database ready at: {db._resolve_target_path()}")
    for tbl, cnt in counts.items():
        print(f"  {tbl}: {cnt}")


if __name__ == "__main__":
    main()
