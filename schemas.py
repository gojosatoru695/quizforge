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


AuditVerdict = Literal["pass", "revise", "reject"]
AuditMode = Literal["AI_AUDITED", "RULE-BASED"]
ReceiptBadgeState = Literal[
    "evidence_missing",
    "evidence_failed",
    "evidence_verified",
    "faculty_approved",
]
ProvenanceBadgeState = Literal["bank", "ai_draft", "ai_verified", "faculty_approved"]

AUDIT_DIMENSION_SPECS: tuple[tuple[str, str, float], ...] = (
    ("single_defensible_answer", "Single Defensible Correct Answer", 12.0),
    ("factual_support", "Factual Support from Attached Evidence", 14.0),
    ("quote_supports_key", "Evidence Quote Supports Correct Key", 12.0),
    ("distinct_options", "Four Distinct Answer Options", 10.0),
    ("plausible_distractors", "Plausible Same-Domain Distractors", 10.0),
    ("clarity_and_assumptions", "Unambiguous Wording & Clear Assumptions", 10.0),
    ("novelty_non_duplicate", "Non-Duplicate vs Question Bank", 8.0),
    ("key_consistency", "Answer-Key & Explanation Consistency", 8.0),
    ("explanation_quality", "Concise Educational Explanation Quality", 8.0),
    ("difficulty_concept_alignment", "Difficulty & Concept Alignment", 8.0),
)


class GroundedCandidateItem(GroundedMCQItem):
    """Grounded MCQ candidate with support explanation, style tracking, and citations."""

    support_explanation: str = Field(
        default="",
        max_length=400,
        description="Short explanation showing how the verbatim evidence quote proves the correct answer.",
    )
    style_example_ids: list[int] = Field(
        default_factory=list,
        description="Bank question IDs supplied only as few-shot style examples (never factual evidence).",
    )
    provider_citations: list[dict[str, object]] = Field(
        default_factory=list,
        description="Supplementary native citations returned by an LLM provider, when present.",
    )
    bloom_level: str = Field(default="understand", max_length=24)
    question_style: str = Field(default="Conceptual", max_length=40)
    distractor_misconceptions: list[dict[str, object]] = Field(
        default_factory=list,
        description="Optional per-wrong-option misconception labels and corrective explanations.",
    )

    @field_validator("support_explanation", "bloom_level", "question_style", mode="before")
    @classmethod
    def _clean_text_meta(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @field_validator("style_example_ids", mode="before")
    @classmethod
    def _clean_style_ids(cls, value: object) -> list[int]:
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            out: list[int] = []
            for item in value:
                try:
                    num = int(item)
                    if num > 0 and num not in out:
                        out.append(num)
                except (TypeError, ValueError):
                    continue
            return out
        return []


class GroundedStudioDraftPayload(BaseModel):
    """Structured LLM payload returned by Course-Grounded Quiz Studio generation."""

    model_config = ConfigDict(extra="ignore")

    subject: str = Field(min_length=2, max_length=60)
    topic: str = Field(min_length=2, max_length=100)
    difficulty: Difficulty
    bloom_level: str = Field(default="understand", max_length=24)
    question_style: str = Field(default="Conceptual", max_length=40)
    distractor_misconceptions: list[dict[str, object]] = Field(
        default_factory=list,
        description="Optional per-wrong-option misconception labels and corrective explanations.",
    )
    questions: list[GroundedCandidateItem]

    @field_validator("subject", "topic", "bloom_level", "question_style", mode="before")
    @classmethod
    def _normalize_headers(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @field_validator("questions")
    @classmethod
    def _validate_questions_count(
        cls, value: list[GroundedCandidateItem]
    ) -> list[GroundedCandidateItem]:
        if not (1 <= len(value) <= 10):
            raise ValueError(f"must contain between 1 and 10 grounded questions (got {len(value)})")
        seen_stems: set[str] = set()
        for idx, item in enumerate(value, start=1):
            norm = _collapse_whitespace(item.question_text).lower()
            if norm in seen_stems:
                raise ValueError(f"question {idx} duplicates an earlier question_text")
            seen_stems.add(norm)
        return value


class DimensionScore(BaseModel):
    """One rubric dimension in the 10-dimension question audit."""

    model_config = ConfigDict(extra="ignore")

    dimension: str = Field(min_length=2, max_length=60)
    label: str = Field(min_length=2, max_length=120)
    score: float = Field(ge=0.0, le=10.0)
    weight: float = Field(gt=0.0, le=100.0)
    passed: bool
    note: str = Field(default="", max_length=300)


class AIAuditProposal(BaseModel):
    """Pydantic-validated output proposed by an AI auditor before deterministic enforcement."""

    model_config = ConfigDict(extra="ignore")

    dimension_scores: dict[str, float]
    findings: list[str] = Field(default_factory=list)
    suggested_repair: str = Field(default="", max_length=500)
    proposed_verdict: AuditVerdict = "revise"

    @field_validator("dimension_scores")
    @classmethod
    def _check_dimensions(cls, value: dict[str, float]) -> dict[str, float]:
        expected = {key for key, _, _ in AUDIT_DIMENSION_SPECS}
        cleaned: dict[str, float] = {}
        for key in expected:
            if key not in value:
                raise ValueError(f"missing audit dimension score: {key}")
            score_val = float(value[key])
            if not (0.0 <= score_val <= 10.0):
                raise ValueError(f"dimension {key} score must be between 0 and 10")
            cleaned[key] = round(score_val, 2)
        return cleaned

    @field_validator("suggested_repair", mode="before")
    @classmethod
    def _strip_repair(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @field_validator("findings", mode="before")
    @classmethod
    def _clean_findings(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [_collapse_whitespace(str(item))[:240] for item in value if _collapse_whitespace(str(item))]


class AuditReport(BaseModel):
    """Deterministic + AI audit output with enforced 0-100 score and threshold verdict."""

    model_config = ConfigDict(extra="ignore")

    question_id: int | None = None
    audit_mode: AuditMode
    auditor_model: str = Field(default="rule-based-v1", max_length=120)
    dimensions: list[DimensionScore]
    deterministic_blockers: list[str] = Field(default_factory=list)
    hard_reject: bool = False
    findings: list[str] = Field(default_factory=list)
    suggested_repair: str = Field(default="", max_length=500)
    pass_threshold: float = Field(default=75.0, ge=1.0, le=100.0)
    revise_threshold: float = Field(default=50.0, ge=0.0, le=99.0)
    quality_score: float = Field(default=0.0, ge=0.0, le=100.0)
    verdict: AuditVerdict = "revise"

    @field_validator("dimensions")
    @classmethod
    def _require_ten_dimensions(cls, value: list[DimensionScore]) -> list[DimensionScore]:
        expected = [key for key, _, _ in AUDIT_DIMENSION_SPECS]
        got = [item.dimension for item in value]
        if set(got) != set(expected) or len(got) != len(expected):
            raise ValueError("audit must include all 10 required dimensions exactly once")
        return value

    @model_validator(mode="after")
    def _compute_score_and_enforce_verdict(self) -> "AuditReport":
        total_weight = sum(d.weight for d in self.dimensions)
        raw_pct = (
            sum((d.score / 10.0) * d.weight for d in self.dimensions) / total_weight * 100.0
            if total_weight > 0
            else 0.0
        )
        computed = round(max(0.0, min(100.0, raw_pct)), 1)

        if self.hard_reject:
            # Deterministic hard failures cannot pass or inflate above reject range.
            computed = min(computed, round(max(0.0, self.revise_threshold - 1.0), 1))
            self.verdict = "reject"
        elif self.deterministic_blockers:
            # Deterministic blockers can never hide behind a passing score or green verdict.
            computed = min(computed, round(max(0.0, self.pass_threshold - 1.0), 1))
            self.verdict = "reject" if computed < self.revise_threshold else "revise"
        elif computed >= self.pass_threshold:
            self.verdict = "pass"
        elif computed >= self.revise_threshold:
            self.verdict = "revise"
        else:
            self.verdict = "reject"

        self.quality_score = computed
        return self


ConfidenceLevel = Literal["guess", "sure", "certain"]
HintCreditPreset = Literal["standard", "gentle", "strict"]
HintValidationStatus = Literal["valid", "replaced_safe_cue", "unavailable"]
HintRungLabel = Literal["Concept Nudge", "Source Passage", "Elimination Help"]


class HintResult(BaseModel):
    """Strict validated schema returned for every generated or offline Hint Ladder rung."""

    model_config = ConfigDict(extra="ignore")

    rung: int = Field(ge=1, le=3)
    rung_label: HintRungLabel
    hint_text: str = Field(default="", max_length=700)
    source_chunk_ids: list[int] = Field(default_factory=list)
    source_quote: str = Field(default="", max_length=500)
    source_filename: str = Field(default="", max_length=200)
    source_locator: str = Field(default="", max_length=200)
    eliminated_options: list[OptionLetter] = Field(default_factory=list)
    remaining_options: list[OptionLetter] = Field(default_factory=list)
    validation_status: HintValidationStatus = "valid"
    guard_notes: list[str] = Field(default_factory=list)
    generation_mode: str = Field(default="RULE-BASED", max_length=40)

    @field_validator("hint_text", "source_quote", "source_filename", "source_locator", mode="before")
    @classmethod
    def _clean_hint_strings(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @field_validator("source_chunk_ids", mode="before")
    @classmethod
    def _clean_chunk_ids(cls, value: object) -> list[int]:
        if not isinstance(value, (list, tuple)):
            return []
        out: list[int] = []
        for x in value:
            try:
                num = int(x)
                if num > 0 and num not in out:
                    out.append(num)
            except (TypeError, ValueError):
                continue
        return out

    @model_validator(mode="after")
    def _check_rung_structure(self) -> "HintResult":
        expected_labels = {1: "Concept Nudge", 2: "Source Passage", 3: "Elimination Help"}
        if self.rung_label != expected_labels[self.rung]:
            raise ValueError(f"rung {self.rung} must have rung_label '{expected_labels[self.rung]}'")
        if self.validation_status != "unavailable":
            if not self.source_chunk_ids:
                raise ValueError("available hint must reference at least one grounded source_chunk_id")
            if not self.hint_text:
                raise ValueError("available hint cannot have empty hint_text")
        if self.rung == 3 and self.validation_status == "valid":
            if len(self.eliminated_options) != 2 or len(set(self.eliminated_options)) != 2:
                raise ValueError("rung 3 valid hint must eliminate exactly 2 distinct incorrect options")
            if len(self.remaining_options) != 2 or set(self.eliminated_options) & set(self.remaining_options):
                raise ValueError("rung 3 remaining_options must be disjoint 2 options")
        return self


class QuizHintSettings(BaseModel):
    """Per-quiz faculty Hint Ladder enablement & partial-credit schedule configuration."""

    model_config = ConfigDict(extra="ignore")

    quiz_id: int = Field(ge=1)
    hints_enabled: bool = True
    credit_preset: HintCreditPreset = "standard"


class QuestionDiagnosticInput(BaseModel):
    """Validated per-question hint, confidence, and timing diagnostic payload at submit."""

    model_config = ConfigDict(extra="ignore")

    question_id: int = Field(ge=1)
    confidence: ConfidenceLevel | None = None
    time_seconds: float = Field(default=0.0, ge=0.0)
    hint_level: int = Field(default=0, ge=0, le=3)
    evidence_chunk_id: int | None = Field(default=None, ge=1)
    evidence_quote: str = Field(default="", max_length=500)
    evidence_locator: str = Field(default="", max_length=200)

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_conf(cls, value: object) -> ConfidenceLevel | None:
        if value is None:
            return None
        cleaned = str(value).strip().lower()
        if not cleaned:
            return None
        if cleaned not in ("guess", "sure", "certain"):
            raise ValueError("confidence must be Guess, Sure, Certain, or None")
        return cleaned  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Feature 4 — Misconception DNA Contracts
# ---------------------------------------------------------------------------

ErrorClassification = Literal[
    "careless_slip",
    "likely_misconception",
    "knowledge_gap",
    "possible_lucky_guess",
    "understood",
    "unclassified",
]
MisconceptionSource = Literal[
    "ai_verified",
    "faculty",
    "bank_import",
    "rule_based",
    "unclassified",
]

CANONICAL_MISCONCEPTION_LABELS: tuple[str, ...] = (
    "concept conflation",
    "incorrect sequence/order",
    "confusing process and thread",
    "confusing primary key and foreign key",
    "boundary-condition misunderstanding",
    "syntax mistaken for runtime behaviour",
    "scope or lifetime confusion",
    "complexity or trade-off inversion",
    "unclassified",
)


class DistractorMisconceptionItem(BaseModel):
    """Structured diagnostic explanation attached to one wrong MCQ distractor."""

    model_config = ConfigDict(extra="ignore")

    option_key: OptionLetter
    misconception_label: str = Field(default="unclassified", min_length=2, max_length=80)
    description: str = Field(default="", max_length=320)
    corrective_explanation: str = Field(default="", max_length=420)
    supporting_chunk_id: int | None = Field(default=None, ge=1)
    evidence_quote: str = Field(default="", max_length=320)
    verified: bool = False
    source: MisconceptionSource = "unclassified"

    @field_validator("option_key", mode="before")
    @classmethod
    def _normalize_option_key(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("must be A, B, C, or D")
        cleaned = value.strip().upper().rstrip(").:")
        if len(cleaned) != 1 or cleaned not in ("A", "B", "C", "D"):
            raise ValueError("must be one of A, B, C, or D")
        return cleaned

    @field_validator("misconception_label", mode="before")
    @classmethod
    def _normalize_label(cls, value: object) -> str:
        cleaned = _collapse_whitespace(str(value or "")).lower()
        if not cleaned or cleaned in ("none", "na", "n/a", "null", "unknown", "other"):
            return "unclassified"
        return cleaned[:80]

    @field_validator("description", "corrective_explanation", "evidence_quote", mode="before")
    @classmethod
    def _clean_text_fields(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @model_validator(mode="after")
    def _validate_specificity(self) -> "DistractorMisconceptionItem":
        if self.misconception_label == "unclassified":
            self.verified = False
            self.source = "unclassified"
            return self
        if len(self.description) < 10:
            raise ValueError("classified distractor misconception requires a student-friendly description (>= 10 chars)")
        if len(self.corrective_explanation) < 10:
            raise ValueError("classified distractor misconception requires a corrective explanation (>= 10 chars)")
        return self


class QuestionMisconceptionsPayload(BaseModel):
    """Per-question set of wrong-option misconception records validated before storage."""

    model_config = ConfigDict(extra="ignore")

    question_id: int | None = Field(default=None, ge=1)
    correct_option: OptionLetter | None = None
    items: list[DistractorMisconceptionItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_unique_wrong_options(self) -> "QuestionMisconceptionsPayload":
        seen: set[str] = set()
        for item in self.items:
            if item.option_key in seen:
                raise ValueError(f"duplicate distractor option_key '{item.option_key}'")
            if self.correct_option is not None and item.option_key == self.correct_option:
                raise ValueError(
                    f"option {item.option_key} is the correct_option and cannot carry a distractor misconception"
                )
            seen.add(item.option_key)
        return self


class MistakeAutopsyExplanation(BaseModel):
    """Grounded RAG response generated on demand for `Explain my mistake`."""

    model_config = ConfigDict(extra="ignore")

    question_id: int = Field(ge=1)
    status: Literal["grounded", "insufficient_evidence"]
    explanation: str = Field(min_length=12, max_length=1200)
    citations: list[dict[str, object]] = Field(default_factory=list)
    next_action: str = Field(default="", max_length=320)
    mode: str = Field(default="RULE-BASED", max_length=40)

    @model_validator(mode="after")
    def _enforce_citation_honesty(self) -> "MistakeAutopsyExplanation":
        if self.status == "insufficient_evidence":
            self.citations = []
        elif self.status == "grounded" and not self.citations:
            raise ValueError("grounded explanation must cite at least one verified Course Brain chunk")
        return self


# ---------------------------------------------------------------------------
# Feature 5 — Adaptive Compass & Self-Healing Bank Contracts
# ---------------------------------------------------------------------------

MasteryBand = Literal["Building Baseline", "Needs Practice", "Developing", "Proficient", "Strong"]
HealthFlag = Literal[
    "healthy",
    "needs_more_data",
    "possible_duplicate",
    "dead_distractor",
    "possible_key_issue",
    "difficulty_mismatch",
    "weak_evidence",
    "low_audit_score",
]


class AdaptiveSessionRequest(BaseModel):
    """Validated student configuration for starting an explicit Adaptive Practice session."""

    model_config = ConfigDict(extra="ignore")

    student_name: str = Field(min_length=2, max_length=60)
    subject: str = Field(min_length=2, max_length=60)
    concepts: list[str] = Field(default_factory=list)
    target_length: int = Field(default=5, ge=3, le=20)
    hints_enabled: bool = True

    @field_validator("student_name", "subject", mode="before")
    @classmethod
    def _clean_req_str(cls, value: object) -> str:
        return _collapse_whitespace(str(value or ""))

    @field_validator("concepts", mode="before")
    @classmethod
    def _clean_concepts(cls, value: object) -> list[str]:
        if not value or not isinstance(value, (list, tuple)):
            return []
        seen: list[str] = []
        for item in value:
            cleaned = _collapse_whitespace(str(item or ""))
            if cleaned and cleaned not in seen:
                seen.append(cleaned)
        return seen


class RepairProposalSubmission(BaseModel):
    """Validated MCQ fields proposed during Self-Healing Bank remediation."""

    model_config = ConfigDict(extra="ignore")

    source_question_id: int = Field(ge=1)
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: OptionLetter
    explanation: str
    evidence_chunk_id: int | None = Field(default=None, ge=1)
    evidence_quote: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def _validate_inner_mcq(self) -> "RepairProposalSubmission":
        MCQItem.model_validate(
            {
                "question_text": self.question_text,
                "option_a": self.option_a,
                "option_b": self.option_b,
                "option_c": self.option_c,
                "option_d": self.option_d,
                "correct_option": self.correct_option,
                "explanation": self.explanation,
            }
        )
        return self


