"""Curated bank and topic-aware Mock Mode engine tests (`mock_bank.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mock_bank import generate_mock_quiz
from schemas import MCQItem, QuizRequest

CORE_SUBJECTS: tuple[str, ...] = (
    "Python Basics",
    "SQL Fundamentals",
    "Data Structures",
    "Operating Systems",
    "LLM Fundamentals",
)


@pytest.mark.parametrize("subject", CORE_SUBJECTS)
@pytest.mark.parametrize("difficulty", ["Easy", "Medium"])
@pytest.mark.parametrize("count", [5, 7, 10])
def test_all_core_subjects_difficulties_and_counts_produce_valid_quizzes(
    subject: str,
    difficulty: str,
    count: int,
) -> None:
    req = QuizRequest(
        subject=subject,
        topic="Core Concepts",
        difficulty=difficulty,  # type: ignore[arg-type]
        num_questions=count,
    )
    payload, notice = generate_mock_quiz(req, seed=42)
    assert payload.subject == subject
    assert payload.difficulty == difficulty
    assert len(payload.questions) == count
    assert "No curated bank" not in notice


def test_option_shuffling_remaps_correct_option_to_original_answer_text() -> None:
    bank_path = Path(__file__).resolve().parent.parent / "data" / "mock_bank" / "python_basics.json"
    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    raw_by_q = {item["question_text"]: item for item in bank["Easy"]}

    req = QuizRequest(subject="Python Basics", topic="Variables", difficulty="Easy", num_questions=5)
    payload, _ = generate_mock_quiz(req, seed=7)

    for q in payload.questions:
        original = raw_by_q[q.question_text]
        orig_correct_text = original[f"option_{original['correct_option'].lower()}"]
        new_correct_text = getattr(q, f"option_{q.correct_option.lower()}")
        assert new_correct_text == orig_correct_text


def test_topic_deadlocks_ranks_deadlock_questions_first() -> None:
    os_bank_path = (
        Path(__file__).resolve().parent.parent / "data" / "mock_bank" / "operating_systems.json"
    )
    os_bank = json.loads(os_bank_path.read_text(encoding="utf-8"))
    deadlock_stems = {
        item["question_text"]
        for item in os_bank["Medium"]
        if any("deadlock" in str(tag).lower() for tag in item.get("tags", []))
        or "deadlock" in item["question_text"].lower()
    }
    assert len(deadlock_stems) >= 2

    req = QuizRequest(
        subject="Operating Systems",
        topic="Deadlocks",
        difficulty="Medium",
        num_questions=5,
    )
    payload, notice = generate_mock_quiz(req, seed=19)
    assert "deadlocks" in notice.lower()
    assert payload.questions[0].question_text in deadlock_stems
    assert payload.questions[1].question_text in deadlock_stems


def test_unseen_subject_uses_generic_template_fallback_and_notice() -> None:
    req = QuizRequest(
        subject="Quantum Computing",
        topic="Qubits and Entanglement",
        difficulty="Medium",
        num_questions=7,
    )
    payload, notice = generate_mock_quiz(req, seed=11)
    assert len(payload.questions) == 7
    assert "No curated bank for 'Quantum Computing'" in notice
    assert any("Qubits" in q.question_text for q in payload.questions)


def test_same_seed_produces_identical_quiz() -> None:
    req = QuizRequest(
        subject="Data Structures",
        topic="Binary Search Trees",
        difficulty="Medium",
        num_questions=6,
    )
    p1, _ = generate_mock_quiz(req, seed=99)
    p2, _ = generate_mock_quiz(req, seed=99)
    assert p1.model_dump() == p2.model_dump()


def test_audit_all_curated_mock_bank_questions() -> None:
    bank_dir = Path(__file__).resolve().parent.parent / "data" / "mock_bank"
    bank_files = sorted(bank_dir.glob("*.json"))
    assert len(bank_files) == 5

    for bank_file in bank_files:
        data = json.loads(bank_file.read_text(encoding="utf-8"))
        seen_stems: set[str] = set()
        for tier in ("Easy", "Medium"):
            items = data[tier]
            assert len(items) >= 12, f"{bank_file.name} {tier} must have >=12 items"
            for item in items:
                validated = MCQItem.model_validate(item)
                norm_stem = " ".join(validated.question_text.lower().split())
                assert norm_stem not in seen_stems, f"Duplicate stem in {bank_file.name}: {norm_stem}"
                seen_stems.add(norm_stem)
                assert len(validated.explanation) >= 15
