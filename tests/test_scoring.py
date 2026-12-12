"""Pure Python scoring and mastery tier unit tests (`scoring.py`)."""

from __future__ import annotations

import pytest

from scoring import build_review_markdown, evaluate, get_mastery_tier


def _sample_questions(n: int = 7) -> list[dict[str, object]]:
    letters = ("A", "B", "C", "D")
    return [
        {
            "question_id": idx,
            "question_text": f"Question stem number {idx} for deterministic scoring verification.",
            "option_a": f"Choice A{idx}",
            "option_b": f"Choice B{idx}",
            "option_c": f"Choice C{idx}",
            "option_d": f"Choice D{idx}",
            "correct_option": letters[(idx - 1) % 4],
            "explanation": f"Explanation detailing why choice {letters[(idx - 1) % 4]} is correct.",
        }
        for idx in range(1, n + 1)
    ]


def test_perfect_partial_zero_and_unanswered_scores() -> None:
    qs = _sample_questions(5)

    perfect = evaluate(qs, {q["question_id"]: q["correct_option"] for q in qs})
    assert (perfect.score, perfect.correct, perfect.incorrect, perfect.unanswered) == (5, 5, 0, 0)
    assert perfect.percentage == 100.0
    assert perfect.tier == "Mastery"

    wrong_map = {
        q["question_id"]: next(c for c in ("A", "B", "C", "D") if c != q["correct_option"])
        for q in qs
    }
    zero = evaluate(qs, wrong_map)
    assert (zero.score, zero.correct, zero.incorrect, zero.unanswered) == (0, 0, 5, 0)
    assert zero.percentage == 0.0
    assert zero.tier == "Needs Revision"

    blank = evaluate(qs, {})
    assert (blank.score, blank.correct, blank.incorrect, blank.unanswered) == (0, 0, 0, 5)
    assert blank.percentage == 0.0

    partial = evaluate(
        qs,
        {
            1: qs[0]["correct_option"],
            2: qs[1]["correct_option"],
            3: next(c for c in ("A", "B", "C", "D") if c != qs[2]["correct_option"]),
        },
    )
    assert (partial.score, partial.correct, partial.incorrect, partial.unanswered) == (2, 2, 1, 2)
    assert partial.percentage == 40.0


def test_rounding_to_one_decimal_and_zero_questions() -> None:
    qs7 = _sample_questions(7)
    res7 = evaluate(qs7, {i: qs7[i - 1]["correct_option"] for i in range(1, 6)})
    # 5 / 7 = 71.4285... -> 71.4
    assert res7.percentage == 71.4
    assert res7.tier == "Proficient"

    empty = evaluate([], {})
    assert empty.score == 0
    assert empty.total == 0
    assert empty.percentage == 0.0
    assert empty.tier == "Needs Revision"


@pytest.mark.parametrize(
    ("pct", "expected"),
    [
        (85.0, "Mastery"),
        (84.9, "Proficient"),
        (65.0, "Proficient"),
        (64.9, "Needs Revision"),
    ],
)
def test_mastery_tier_boundaries(pct: float, expected: str) -> None:
    assert get_mastery_tier(pct) == expected


def test_build_review_markdown_outputs_clean_report() -> None:
    qs = _sample_questions(5)
    score_res = evaluate(qs, {1: qs[0]["correct_option"]})
    md = build_review_markdown(
        student_name="Aarav Sharma",
        subject="Python Basics",
        topic="Loops",
        difficulty="Easy",
        score_result=score_res,
        attempt_id=42,
    )
    assert "Attempt Review Report (#42)" in md
    assert "Aarav Sharma" in md
    assert "[CORRECT]" in md
    assert "[UNANSWERED]" in md
