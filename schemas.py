"""Pydantic v2 contracts and user-friendly validation error formatting.

All untrusted inputs—both faculty form fields (`QuizRequest`) and raw LLM JSON
responses (`QuizPayload`, `MCQItem`)—pass through these strict validators before
entering application state or SQLite storage.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Difficulty = Literal["Easy", "Medium"]
OptionLetter = Literal["A", "B", "C", "D"]
BloomLevel = Literal["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]

_FIELD_LABELS: dict[str, str] = {
    "subject": "Subject",
    "topic": "Topic",
    "difficulty": "Difficulty",
    "num_questions": "Number of questions",
    "question_text": "Question text",
    "option_a": "Option A",
    "option_b": "Option B",
    "option_c": "Option C",
    "option_d": "Option D",
    "correct_option": "Correct option",
    "explanation": "Explanation",
    "questions": "Questions",
}


def _collapse_whitespace(text: str) -> str:
    """Collapse internal runs of whitespace into single spaces."""
    return " ".join(text.strip().split())


def _has_control_chars(raw: str) -> bool:
    """Detect ASCII control characters (including newlines, tabs, and DEL)."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in raw)


def _validate_clean_text(
    value: Any,
    label: str,
    min_len: int,
    max_len: int,
    *,
    collapse_ws: bool = True,
    min_letters: int = 0,
    reject_control_chars: bool = False,
) -> str:
    """Validate string type, character bounds, control chars, and minimum letters."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be plain text")
    if reject_control_chars and _has_control_chars(value):
        raise ValueError("cannot contain control characters or line breaks")

    cleaned = _collapse_whitespace(value) if collapse_ws else value.strip()
    if not cleaned:
        raise ValueError("cannot be blank")
    if len(cleaned) < min_len:
        raise ValueError(f"must be at least {min_len} characters (got {len(cleaned)})")
    if len(cleaned) > max_len:
        raise ValueError(f"must be at most {max_len} characters (got {len(cleaned)})")
    if min_letters > 0:
        letter_count = sum(1 for ch in cleaned if ch.isalpha())
        if letter_count < min_letters:
            raise ValueError(f"needs at least {min_letters} letters")
    return cleaned


class MCQItem(BaseModel):
    """Single validated multiple-choice question with four distinct options."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    question_text: str = Field(..., description="Conceptual question stem (10-400 chars).")
    option_a: str = Field(..., description="Choice A text (1-200 chars).")
    option_b: str = Field(..., description="Choice B text (1-200 chars).")
    option_c: str = Field(..., description="Choice C text (1-200 chars).")
    option_d: str = Field(..., description="Choice D text (1-200 chars).")
    correct_option: OptionLetter = Field(..., description="Canonical answer key: A, B, C, or D.")
    explanation: str = Field(..., description="Concise educational explanation (15-500 chars).")

    @field_validator("question_text", mode="before")
    @classmethod
    def _check_question_text(cls, value: Any) -> str:
        return _validate_clean_text(value, "Question text", 10, 400, collapse_ws=False)

    @field_validator("option_a", "option_b", "option_c", "option_d", mode="before")
    @classmethod
    def _check_option_text(cls, value: Any, info: Any) -> str:
        label = _FIELD_LABELS.get(info.field_name, info.field_name)
        return _validate_clean_text(value, label, 1, 200, collapse_ws=False)

    @field_validator("correct_option", mode="before")
    @classmethod
    def _normalize_correct_option(cls, value: Any) -> Any:
        # Accept common LLM formatting quirks like "b", " B ", "B)", or "b."
        if not isinstance(value, str):
            raise ValueError("must be one of A, B, C, or D")
        cleaned = value.strip().upper()
        match = re.fullmatch(r"([A-D])[.):\s]*", cleaned)
        if match:
            return match.group(1)
        raise ValueError("must be one of A, B, C, or D")

    @field_validator("explanation", mode="before")
    @classmethod
    def _check_explanation(cls, value: Any) -> str:
        return _validate_clean_text(value, "Explanation", 15, 500, collapse_ws=False)

    @model_validator(mode="after")
    def _check_distinct_options(self) -> MCQItem:
        normalized = [
            _collapse_whitespace(opt).lower()
            for opt in (self.option_a, self.option_b, self.option_c, self.option_d)
        ]
        if len(set(normalized)) != 4:
            raise ValueError("all four options (A, B, C, D) must be distinct")
        return self


class QuizRequest(BaseModel):
    """Strictly validated quiz generation parameters from the Studio form."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    subject: str = Field(..., description="Course subject (2-60 chars, >= 2 letters).")
    topic: str = Field(..., description="Lecture topic (2-100 chars, >= 2 letters).")
    difficulty: Difficulty = Field(..., description="Difficulty tier: Easy or Medium.")
    num_questions: int = Field(default=5, description="Question count (5-10).")

    @field_validator("subject", mode="before")
    @classmethod
    def _check_subject(cls, value: Any) -> str:
        return _validate_clean_text(
            value,
            "Subject",
            2,
            60,
            collapse_ws=True,
            min_letters=2,
            reject_control_chars=True,
        )

    @field_validator("topic", mode="before")
    @classmethod
    def _check_topic(cls, value: Any) -> str:
        return _validate_clean_text(
            value,
            "Topic",
            2,
            100,
            collapse_ws=True,
            min_letters=2,
            reject_control_chars=True,
        )

    @field_validator("difficulty", mode="before")
    @classmethod
    def _check_difficulty(cls, value: Any) -> Any:
        if value not in ("Easy", "Medium"):
            raise ValueError("must be 'Easy' or 'Medium'")
        return value

    @field_validator("num_questions", mode="before")
    @classmethod
    def _check_num_questions(cls, value: Any) -> int:
        # Reject booleans explicitly because bool subclasses int in Python.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("must be a whole number between 5 and 10")
        if not (5 <= value <= 10):
            raise ValueError("must be between 5 and 10")
        return value


class QuizPayload(BaseModel):
    """Validated quiz bundle emitted by Live LLM or Mock Mode."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    subject: str
    topic: str
    difficulty: Difficulty
    questions: list[MCQItem]

    @field_validator("subject", mode="before")
    @classmethod
    def _check_payload_subject(cls, value: Any) -> str:
        return _validate_clean_text(value, "Subject", 2, 60, collapse_ws=True)

    @field_validator("topic", mode="before")
    @classmethod
    def _check_payload_topic(cls, value: Any) -> str:
        return _validate_clean_text(value, "Topic", 2, 100, collapse_ws=True)

    @field_validator("difficulty", mode="before")
    @classmethod
    def _check_payload_difficulty(cls, value: Any) -> Any:
        if value not in ("Easy", "Medium"):
            raise ValueError("must be 'Easy' or 'Medium'")
        return value

    @field_validator("questions")
    @classmethod
    def _check_questions(cls, value: list[MCQItem]) -> list[MCQItem]:
        if not (5 <= len(value) <= 10):
            raise ValueError(f"must contain between 5 and 10 items (got {len(value)})")
        seen_stems: set[str] = set()
        for idx, item in enumerate(value, start=1):
            norm_stem = _collapse_whitespace(item.question_text).lower()
            if norm_stem in seen_stems:
                raise ValueError(f"question {idx} duplicates an earlier question_text")
            seen_stems.add(norm_stem)
        return value


def friendly_errors(exc: ValidationError) -> list[str]:
    """Convert a Pydantic ValidationError into concise UI-ready error messages."""
    messages: list[str] = []
    for err in exc.errors():
        loc = err.get("loc", ())
        msg = str(err.get("msg", "Invalid value"))
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]

        if not loc:
            prefix = "Validation"
        elif len(loc) >= 3 and loc[0] == "questions" and isinstance(loc[1], int):
            field_label = _FIELD_LABELS.get(str(loc[2]), str(loc[2]))
            prefix = f"Question {loc[1] + 1} · {field_label}"
        else:
            last = str(loc[-1])
            prefix = _FIELD_LABELS.get(last, last.replace("_", " ").title())

        formatted = f"{prefix}: {msg}"
        if formatted not in messages:
            messages.append(formatted)
    return messages


class BankImportRow(MCQItem):
    """Single row validated during CSV/XLSX/JSON/LLM Question Bank import."""

    subject: str
    topic: str
    difficulty: Difficulty
    concept: str = ""
    bloom_level: BloomLevel = "Understand"
    tags: list[str] = Field(default_factory=list)
    source_reference: str = ""

    @field_validator("subject", mode="before")
    @classmethod
    def _check_bank_subject(cls, value: Any) -> str:
        return _validate_clean_text(value, "Subject", 2, 60, collapse_ws=True, min_letters=2, reject_control_chars=True)

    @field_validator("topic", mode="before")
    @classmethod
    def _check_bank_topic(cls, value: Any) -> str:
        return _validate_clean_text(value, "Topic", 2, 100, collapse_ws=True, min_letters=2, reject_control_chars=True)

    @field_validator("difficulty", mode="before")
    @classmethod
    def _check_bank_diff(cls, value: Any) -> str:
        if isinstance(value, str):
            norm = value.strip().capitalize()
            if norm in ("Easy", "Medium"):
                return norm
        raise ValueError("must be 'Easy' or 'Medium'")

    @field_validator("bloom_level", mode="before")
    @classmethod
    def _normalize_bloom(cls, value: Any) -> str:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "Understand"
        if isinstance(value, str):
            norm = value.strip().capitalize()
            if norm in ("Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"):
                return norm
        raise ValueError("must be one of Remember, Understand, Apply, Analyze, Evaluate, Create")

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            parts = [p.strip().lower() for p in re.split(r"[,;|]", value) if p.strip()]
            return list(dict.fromkeys(parts))[:10]
        if isinstance(value, (list, tuple)):
            parts = [str(p).strip().lower() for p in value if str(p).strip()]
            return list(dict.fromkeys(parts))[:10]
        raise ValueError("tags must be a comma-separated string or JSON list")

    @field_validator("concept", mode="before")
    @classmethod
    def _normalize_concept(cls, value: Any) -> str:
        if value is None:
            return ""
        return _collapse_whitespace(str(value))[:100]

    @field_validator("source_reference", mode="before")
    @classmethod
    def _normalize_source_ref(cls, value: Any) -> str:
        if value is None:
            return ""
        return _collapse_whitespace(str(value))[:200]


class RetrievalChunkHit(BaseModel):
    """Structured search hit returned by the Course Brain hybrid retrieval service."""

    chunk_id: int
    document_id: int
    original_filename: str
    subject: str
    source_locator: str
    page_number: int | None = None
    section_title: str | None = None
    snippet: str
    content: str
    retrieval_mode: str
    keyword_score: float = 0.0
    vector_score: float = 0.0
    fusion_score: float = 0.0


class GroundedMCQItem(MCQItem):
    """Candidate MCQ anchored explicitly to retrieved course-chunk evidence."""

    concept: str = ""
    bloom_level: BloomLevel = "Understand"
    tags: list[str] = Field(default_factory=list)
    chunk_ids: list[int] = Field(default_factory=list)
    evidence_quote: str = ""

    @field_validator("bloom_level", mode="before")
    @classmethod
    def _norm_grounded_bloom(cls, value: Any) -> str:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "Understand"
        if isinstance(value, str) and value.strip().capitalize() in (
            "Remember",
            "Understand",
            "Apply",
            "Analyze",
            "Evaluate",
            "Create",
        ):
            return value.strip().capitalize()
        return "Understand"


class GroundedQuizDraftPayload(BaseModel):
    """Draft payload generated cleanly during Knowledge Galaxy `Fill this gap`."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    subject: str
    topic: str
    difficulty: Difficulty
    questions: list[GroundedMCQItem]

    @field_validator("questions")
    @classmethod
    def _check_gap_questions(cls, value: list[GroundedMCQItem]) -> list[GroundedMCQItem]:
        if not (1 <= len(value) <= 10):
            raise ValueError(f"must contain between 1 and 10 grounded questions (got {len(value)})")
        seen_stems: set[str] = set()
        for idx, item in enumerate(value, start=1):
            norm = _collapse_whitespace(item.question_text).lower()
            if norm in seen_stems:
                raise ValueError(f"question {idx} duplicates an earlier question_text")
            seen_stems.add(norm)
        return value
