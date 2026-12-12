"""Pure Python deterministic quiz scoring and Markdown report generation.

Contains zero Streamlit or SQLite dependencies so evaluation rules can be
unit-tested in isolation and reused across DB persistence and UI layers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import csv
import io
from typing import Any

from pydantic import BaseModel, Field

from schemas import MCQItem


class QuestionReviewRow(BaseModel):
    """Per-question evaluation outcome for UI rendering and persistence."""

    question_id: int | None = None
    question_number: int = Field(..., ge=1)
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    selected_option: str | None = None
    correct_option: str
    is_correct: bool
    is_unanswered: bool
    explanation: str


class ScoreResult(BaseModel):
    """Deterministic scoring summary for a student's quiz submission."""

    score: int = Field(..., ge=0)
    total: int = Field(..., ge=0)
    correct: int = Field(..., ge=0)
    incorrect: int = Field(..., ge=0)
    unanswered: int = Field(..., ge=0)
    percentage: float = Field(..., ge=0.0, le=100.0)
    tier: str
    per_question: list[QuestionReviewRow]


def get_mastery_tier(percentage: float) -> str:
    """Map an accuracy percentage (0-100) to its Mastery Tier label."""
    if percentage >= 85.0:
        return "Mastery"
    if percentage >= 65.0:
        return "Proficient"
    return "Needs Revision"


def _normalize_selected(raw_choice: Any) -> str | None:
    """Normalize a student's selected choice to A/B/C/D or None if unanswered."""
    if raw_choice is None:
        return None
    if not isinstance(raw_choice, str):
        raise ValueError(f"Selected option must be a string or None, got {type(raw_choice).__name__}.")
    cleaned = raw_choice.strip().upper()
    if not cleaned:
        return None
    if cleaned not in ("A", "B", "C", "D"):
        raise ValueError(f"Invalid selected option '{raw_choice}'; expected A, B, C, or D.")
    return cleaned


def _extract_field(item: MCQItem | Mapping[str, Any], key: str) -> Any:
    if isinstance(item, MCQItem):
        return getattr(item, key)
    return item[key]


def evaluate(
    questions: Sequence[MCQItem | Mapping[str, Any]],
    answers: Mapping[int | str, str | None],
) -> ScoreResult:
    """Evaluate a sequence of questions against student answers deterministically.

    Supports answer maps keyed by `question_id` (int or str) when database rows
    are passed, or 1-based `question_number` when evaluating in-memory `MCQItem`s.
    """
    total = len(questions)
    if total == 0:
        return ScoreResult(
            score=0,
            total=0,
            correct=0,
            incorrect=0,
            unanswered=0,
            percentage=0.0,
            tier=get_mastery_tier(0.0),
            per_question=[],
        )

    rows: list[QuestionReviewRow] = []
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0

    for idx, item in enumerate(questions, start=1):
        raw_qid = None if isinstance(item, MCQItem) else item.get("question_id")
        qid = int(raw_qid) if raw_qid is not None else None
        correct_opt = str(_extract_field(item, "correct_option")).strip().upper()

        raw_choice: Any = None
        if qid is not None:
            if qid in answers:
                raw_choice = answers[qid]
            elif str(qid) in answers:
                raw_choice = answers[str(qid)]
        if raw_choice is None and idx in answers:
            raw_choice = answers[idx]
        elif raw_choice is None and str(idx) in answers:
            raw_choice = answers[str(idx)]

        selected_opt = _normalize_selected(raw_choice)
        is_unanswered = selected_opt is None
        is_correct = (not is_unanswered) and (selected_opt == correct_opt)

        if is_unanswered:
            unanswered_count += 1
        elif is_correct:
            correct_count += 1
        else:
            incorrect_count += 1

        rows.append(
            QuestionReviewRow(
                question_id=qid,
                question_number=idx,
                question_text=str(_extract_field(item, "question_text")),
                option_a=str(_extract_field(item, "option_a")),
                option_b=str(_extract_field(item, "option_b")),
                option_c=str(_extract_field(item, "option_c")),
                option_d=str(_extract_field(item, "option_d")),
                selected_option=selected_opt,
                correct_option=correct_opt,
                is_correct=is_correct,
                is_unanswered=is_unanswered,
                explanation=str(_extract_field(item, "explanation")),
            )
        )

    percentage = round((correct_count / total) * 100.0, 1)
    return ScoreResult(
        score=correct_count,
        total=total,
        correct=correct_count,
        incorrect=incorrect_count,
        unanswered=unanswered_count,
        percentage=percentage,
        tier=get_mastery_tier(percentage),
        per_question=rows,
    )


def build_review_markdown(
    attempt_details: Mapping[str, Any] | None = None,
    *,
    student_name: str = "",
    subject: str = "",
    topic: str = "",
    difficulty: str = "",
    score_result: ScoreResult | None = None,
    attempted_at: str = "",
    attempt_id: int | str = "",
) -> str:
    """Build a downloadable Markdown review report from attempt details or a ScoreResult."""
    if attempt_details is not None:
        a_id = attempt_details.get("attempt_id", attempt_id)
        s_name = str(attempt_details.get("student_name", student_name or "Student"))
        subj = str(attempt_details.get("subject", subject))
        top = str(attempt_details.get("topic", topic))
        diff = str(attempt_details.get("difficulty", difficulty))
        score_val = int(attempt_details["score"])
        total_val = int(attempt_details["total_questions"])
        pct_val = float(attempt_details["percentage"])
        tier_val = str(attempt_details.get("tier") or get_mastery_tier(pct_val))
        ts_val = str(attempt_details.get("attempted_at_local") or attempt_details.get("attempted_at") or attempted_at or "N/A")
        items = list(attempt_details.get("per_question") or attempt_details.get("review_items") or [])
    elif score_result is not None:
        a_id = attempt_id or "Latest"
        s_name = student_name or "Student"
        subj = subject
        top = topic
        diff = difficulty
        score_val = score_result.score
        total_val = score_result.total
        pct_val = score_result.percentage
        tier_val = score_result.tier
        ts_val = attempted_at or "N/A"
        items = [row.model_dump() for row in score_result.per_question]
    else:
        raise ValueError("Provide either `attempt_details` or `score_result`.")

    header_suffix = f" (#{a_id})" if a_id != "" else ""
    lines = [
        f"# QuizForge AI — Attempt Review Report{header_suffix}",
        "",
        f"- **Student:** {s_name}",
        f"- **Subject:** {subj}",
        f"- **Topic:** {top}",
        f"- **Difficulty:** {diff}",
        f"- **Score:** {score_val} / {total_val} ({pct_val:.1f}%)",
        f"- **Mastery Tier:** {tier_val}",
        f"- **Attempted At:** {ts_val}",
        "",
        "---",
        "",
        "## Question-by-Question Review",
        "",
    ]

    for idx, item in enumerate(items, start=1):
        q_num = item.get("question_number", idx)
        is_correct = bool(item.get("is_correct"))
        selected = item.get("selected_option")
        is_unanswered = bool(item.get("is_unanswered", selected is None))

        if is_correct:
            status = "CORRECT"
        elif is_unanswered:
            status = "UNANSWERED"
        else:
            status = "INCORRECT"

        lines.extend(
            [
                f"### Q{q_num}. {item['question_text']} [{status}]",
                f"- **A:** {item['option_a']}",
                f"- **B:** {item['option_b']}",
                f"- **C:** {item['option_c']}",
                f"- **D:** {item['option_d']}",
                f"- **Your Answer:** {selected or 'Unanswered'}",
                f"- **Correct Answer:** {item['correct_option']}",
                f"- **Explanation:** {item['explanation']}",
                "",
            ]
        )
    return "\n".join(lines)


def build_analytics_csv(attempts: Sequence[Mapping[str, Any]]) -> str:
    """Export filtered attempt analytics rows cleanly as CSV text."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "attempt_id",
            "quiz_id",
            "quiz_code",
            "student_name",
            "subject",
            "topic",
            "difficulty",
            "score",
            "total_questions",
            "unanswered",
            "percentage",
            "mastery_tier",
            "attempted_at",
        ]
    )
    for row in attempts:
        pct = float(row.get("percentage", 0.0))
        writer.writerow(
            [
                row.get("attempt_id", ""),
                row.get("quiz_id", ""),
                row.get("quiz_code", ""),
                row.get("student_name", ""),
                row.get("subject", ""),
                row.get("topic", ""),
                row.get("difficulty", ""),
                row.get("score", 0),
                row.get("total_questions", 0),
                row.get("unanswered", 0),
                pct,
                row.get("tier") or get_mastery_tier(pct),
                row.get("attempted_at_local") or row.get("attempted_at") or "",
            ]
        )
    return buf.getvalue()
