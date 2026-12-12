"""Pydantic v2 domain models, validation rules, and deterministic grading helpers.

This module acts as the strict data contract boundary between:
1. User/UI inputs (`QuizRequest`)
2. AI-generated or mock quiz payloads (`QuizPayload`, `MCQItem`)
3. Deterministic student attempt grading (`evaluate_quiz_attempt`, `get_mastery_badge`)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DifficultyLevel = Literal["Easy", "Medium"]
OptionChoice = Literal["A", "B", "C", "D"]

MIN_QUESTIONS = 5
MAX_QUESTIONS = 10


def _strip_non_empty_text(
    value: Any,
    field_label: str,
    min_length: int = 1,
    require_alnum: bool = False,
) -> str:
    """Validate that a value is a non-empty string after trimming whitespace."""
    if not isinstance(value, str):
        raise ValueError(f"{field_label} must be a string.")
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValueError(f"{field_label} cannot be empty or whitespace only.")
    if len(cleaned) < min_length:
        raise ValueError(
            f"{field_label} must be at least {min_length} characters long (got {len(cleaned)})."
        )
    if require_alnum and not any(ch.isalnum() for ch in cleaned):
        raise ValueError(
            f"{field_label} must include letters or digits, not only punctuation or symbols."
        )
    return cleaned


class QuizRequest(BaseModel):
    """Strictly validated parameters for generating a university-grade MCQ quiz."""

    model_config = ConfigDict(str_strip_whitespace=True)

    subject: str = Field(..., min_length=2, max_length=100, description="Academic subject name.")
    topic: str = Field(..., min_length=2, max_length=150, description="Specific lecture topic.")
    difficulty: DifficultyLevel = Field(..., description="Cognitive complexity level.")
    num_questions: int = Field(
        default=5,
        ge=MIN_QUESTIONS,
        le=MAX_QUESTIONS,
        description="Number of MCQs to generate (5 to 10 inclusive).",
    )

    @field_validator("subject", mode="before")
    @classmethod
    def _validate_subject(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "subject", min_length=2, require_alnum=True)

    @field_validator("topic", mode="before")
    @classmethod
    def _validate_topic(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "topic", min_length=2, require_alnum=True)

    @field_validator("num_questions", mode="before")
    @classmethod
    def _reject_boolean_num_questions(cls, value: Any) -> Any:
        # In Python, bool subclasses int (True == 1), so reject booleans explicitly.
        if isinstance(value, bool):
            raise ValueError("num_questions must be an integer between 5 and 10, not a boolean.")
        return value


class MCQItem(BaseModel):
    """Single multiple-choice question with four distinct options and explanation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    question_text: str = Field(..., min_length=10, description="Clear conceptual question prompt.")
    option_a: str = Field(..., min_length=1, description="Choice A text.")
    option_b: str = Field(..., min_length=1, description="Choice B text.")
    option_c: str = Field(..., min_length=1, description="Choice C text.")
    option_d: str = Field(..., min_length=1, description="Choice D text.")
    correct_option: OptionChoice = Field(..., description="Canonical answer key: A, B, C, or D.")
    explanation: str = Field(
        ...,
        min_length=15,
        description="Concise educational explanation of the correct answer.",
    )

    @field_validator("question_text", mode="before")
    @classmethod
    def _validate_question_text(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "question_text", min_length=10)

    @field_validator("option_a", "option_b", "option_c", "option_d", mode="before")
    @classmethod
    def _validate_option_text(cls, value: Any, info: Any) -> str:
        return _strip_non_empty_text(value, info.field_name, min_length=1)

    @field_validator("correct_option", mode="before")
    @classmethod
    def _normalize_correct_option(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("explanation", mode="before")
    @classmethod
    def _validate_explanation(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "explanation", min_length=15)

    @model_validator(mode="after")
    def _ensure_distinct_options(self) -> MCQItem:
        # Case-insensitive uniqueness prevents trivial duplicate distractors.
        normalized = [
            self.option_a.strip().lower(),
            self.option_b.strip().lower(),
            self.option_c.strip().lower(),
            self.option_d.strip().lower(),
        ]
        if len(set(normalized)) != 4:
            raise ValueError("All four options (option_a..option_d) must be distinct.")
        return self


class QuizPayload(BaseModel):
    """Validated quiz bundle returned by the LLM or mock bank and stored in SQLite."""

    model_config = ConfigDict(str_strip_whitespace=True)

    subject: str = Field(..., min_length=2, max_length=100)
    topic: str = Field(..., min_length=2, max_length=150)
    difficulty: DifficultyLevel
    questions: list[MCQItem] = Field(..., description="List of 5 to 10 validated MCQ items.")

    @field_validator("subject", mode="before")
    @classmethod
    def _validate_subject(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "subject", min_length=2, require_alnum=True)

    @field_validator("topic", mode="before")
    @classmethod
    def _validate_topic(cls, value: Any) -> str:
        return _strip_non_empty_text(value, "topic", min_length=2, require_alnum=True)

    @field_validator("questions")
    @classmethod
    def _validate_question_count(cls, value: list[MCQItem]) -> list[MCQItem]:
        if not (MIN_QUESTIONS <= len(value) <= MAX_QUESTIONS):
            raise ValueError(
                f"Quiz must contain between {MIN_QUESTIONS} and {MAX_QUESTIONS} questions "
                f"(received {len(value)})."
            )
        return value


class AttemptAnswerItem(BaseModel):
    """Per-question student response record serialized inside attempts.answers_json."""

    question_id: int | None = None
    question_order: int = Field(..., ge=1)
    selected_option: OptionChoice | None = None
    correct_option: OptionChoice
    is_correct: bool
    is_unanswered: bool


class AttemptEvaluation(BaseModel):
    """Deterministic scoring summary for a completed quiz attempt."""

    score: int = Field(..., ge=0)
    total_questions: int = Field(..., ge=1)
    percentage: float = Field(..., ge=0.0, le=100.0)
    correct_count: int = Field(..., ge=0)
    incorrect_count: int = Field(..., ge=0)
    unanswered_count: int = Field(..., ge=0)
    mastery_badge: str
    answers: list[AttemptAnswerItem]


def get_mastery_badge(percentage: float) -> str:
    """Map an accuracy percentage (0-100) to the academic mastery tier."""
    if percentage >= 85.0:
        return "Mastery"
    if percentage >= 65.0:
        return "Proficient"
    return "Needs Revision"


def format_attempt_report_markdown(attempt_details: Mapping[str, Any]) -> str:
    """Format a complete graded attempt review report as downloadable Markdown."""
    lines = [
        f"# QuizForge AI — Attempt Review Report (#{attempt_details['attempt_id']})",
        "",
        f"- **Student:** {attempt_details['student_name']}",
        f"- **Subject:** {attempt_details['subject']}",
        f"- **Topic:** {attempt_details['topic']}",
        f"- **Difficulty:** {attempt_details['difficulty']}",
        f"- **Score:** {attempt_details['score']} / {attempt_details['total_questions']} ({attempt_details['percentage']}%)",
        f"- **Mastery Tier:** {attempt_details['mastery_badge']}",
        f"- **Attempted At:** {attempt_details.get('attempted_at', 'N/A')}",
        "",
        "---",
        "",
        "## Question-by-Question Breakdown",
        "",
    ]

    for item in attempt_details.get("review_items", []):
        if item["is_correct"]:
            status_label = "CORRECT"
        elif item["is_unanswered"]:
            status_label = "UNANSWERED"
        else:
            status_label = "INCORRECT"

        selected_opt = item["selected_option"] or "None"
        correct_opt = item["correct_option"]
        lines.extend(
            [
                f"### Q{item['question_number']}. {item['question_text']} [{status_label}]",
                f"- **A:** {item['option_a']}",
                f"- **B:** {item['option_b']}",
                f"- **C:** {item['option_c']}",
                f"- **D:** {item['option_d']}",
                f"- **Your Answer:** {selected_opt}",
                f"- **Correct Answer:** {correct_opt}",
                f"- **Explanation:** {item['explanation']}",
                "",
            ]
        )
    return "\n".join(lines)


def evaluate_quiz_attempt(
    questions: Sequence[MCQItem | Mapping[str, Any]],
    selected_answers: Mapping[int | str, str | None],
) -> AttemptEvaluation:
    """Score a quiz attempt deterministically from ordered questions and user choices.

    Supports answer maps keyed by `question_id` (int or str) when database rows
    are passed, or 1-based question index when in-memory `MCQItem` instances are used.
    """
    if not questions:
        raise ValueError("Cannot evaluate an attempt with zero questions.")

    answer_records: list[AttemptAnswerItem] = []
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0

    for order_idx, item in enumerate(questions, start=1):
        if isinstance(item, MCQItem):
            question_id: int | None = None
            correct_opt = item.correct_option
        else:
            raw_qid = item.get("question_id")
            question_id = int(raw_qid) if raw_qid is not None else None
            correct_opt = str(item["correct_option"]).strip().upper()

        # Look up by database question_id first, then fall back to 1-based order key.
        raw_choice: str | None = None
        if question_id is not None:
            if question_id in selected_answers:
                raw_choice = selected_answers[question_id]
            elif str(question_id) in selected_answers:
                raw_choice = selected_answers[str(question_id)]
        if raw_choice is None and order_idx in selected_answers:
            raw_choice = selected_answers[order_idx]
        elif raw_choice is None and str(order_idx) in selected_answers:
            raw_choice = selected_answers[str(order_idx)]

        normalized_choice: OptionChoice | None = None
        if isinstance(raw_choice, str) and raw_choice.strip():
            candidate = raw_choice.strip().upper()
            if candidate not in ("A", "B", "C", "D"):
                raise ValueError(
                    f"Invalid selected option '{raw_choice}' for question {order_idx}."
                )
            normalized_choice = candidate  # type: ignore[assignment]

        is_unanswered = normalized_choice is None
        is_correct = normalized_choice == correct_opt

        if is_unanswered:
            unanswered_count += 1
        elif is_correct:
            correct_count += 1
        else:
            incorrect_count += 1

        answer_records.append(
            AttemptAnswerItem(
                question_id=question_id,
                question_order=order_idx,
                selected_option=normalized_choice,
                correct_option=correct_opt,  # type: ignore[arg-type]
                is_correct=is_correct,
                is_unanswered=is_unanswered,
            )
        )

    total = len(questions)
    percentage = round((correct_count / total) * 100.0, 1)

    return AttemptEvaluation(
        score=correct_count,
        total_questions=total,
        percentage=percentage,
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        unanswered_count=unanswered_count,
        mastery_badge=get_mastery_badge(percentage),
        answers=answer_records,
    )
