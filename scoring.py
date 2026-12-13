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

HINT_CREDIT_PRESETS: dict[str, dict[str, Any]] = {
    "standard": {
        "label": "Standard (1.00 / 0.75 / 0.50 / 0.25)",
        "description": "Balanced partial credit: Rung 1 caps at 0.75, Rung 2 at 0.50, Rung 3 at 0.25.",
        "weights": {0: 1.00, 1: 0.75, 2: 0.50, 3: 0.25},
    },
    "gentle": {
        "label": "Gentle Support (1.00 / 0.85 / 0.65 / 0.40)",
        "description": "Encourages formative scaffolding with higher credit retention on hints.",
        "weights": {0: 1.00, 1: 0.85, 2: 0.65, 3: 0.40},
    },
    "strict": {
        "label": "Strict Mastery (1.00 / 0.60 / 0.30 / 0.10)",
        "description": "Near-exam grading weight reserving most points for unassisted answers.",
        "weights": {0: 1.00, 1: 0.60, 2: 0.30, 3: 0.10},
    },
}

DIAGNOSTIC_SIGNAL_META: dict[str, dict[str, str]] = {
    "likely_misconception": {
        "label": "Likely Misconception",
        "tone": "rose",
        "summary": "Selected with high confidence (`Sure`/`Certain`) and matches a verified distractor misconception.",
    },
    "careless_slip": {
        "label": "Possible Careless Slip",
        "tone": "amber",
        "summary": "Marked quickly relative to your own baseline while unsure — double-check details next attempt.",
    },
    "knowledge_gap": {
        "label": "Possible Knowledge Gap",
        "tone": "warn",
        "summary": "Missed with low or uncertain confidence; reviewing core definitions should help.",
    },
    "possible_lucky_guess": {
        "label": "Possible Lucky Guess",
        "tone": "amber",
        "summary": "Answered correctly while marked as a `Guess` — worth revisiting to solidify understanding.",
    },
    "understood": {
        "label": "Appears Understood",
        "tone": "mint",
        "summary": "Answered correctly with confident certainty (`Sure`/`Certain`).",
    },
    "unclassified": {
        "label": "Unclassified Signal",
        "tone": "slate",
        "summary": "Not enough verified confidence, timing, or distractor metadata to classify safely.",
    },
}


def get_error_signal_meta(signal: str | None) -> dict[str, str]:
    """Return cautious display metadata for a diagnostic error/understanding signal."""
    key = str(signal or "unclassified").strip().lower()
    return dict(DIAGNOSTIC_SIGNAL_META.get(key, DIAGNOSTIC_SIGNAL_META["unclassified"]))


def classify_answer_signal(
    *,
    is_correct: bool,
    is_unanswered: bool,
    confidence: str | None = None,
    time_seconds: float | None = None,
    hint_level: int = 0,
    verified_misconception_label: str | None = None,
    student_median_time: float | None = None,
    student_timed_count: int = 0,
) -> str:
    """Assign a cautious, deterministic diagnostic signal without overclaiming.

    These labels are instructional signals (never psychological diagnoses):
    - `possible_lucky_guess`: correct with `guess` confidence.
    - `understood`: correct with `sure` or `certain` confidence.
    - `careless_slip`: wrong, low confidence (`guess`), and unusually short time
      compared to the student's own prior timed history (`>= 3` timed responses).
    - `likely_misconception`: wrong, high confidence (`sure`/`certain`), and linked
      to a verified non-`unclassified` distractor misconception.
    - `knowledge_gap`: wrong with low/unknown confidence (when positive signal
      metadata exists) and no verified misconception label.
    - `unclassified`: conservative fallback when unanswered or signal metadata is missing.
    """
    _ = hint_level  # preserved in signature for future diagnostic extensions
    if is_unanswered:
        return "unclassified"

    clean_conf = str(confidence or "").strip().lower()
    if clean_conf not in ("guess", "sure", "certain"):
        clean_conf = ""

    t_val = 0.0
    if time_seconds is not None:
        try:
            t_val = max(0.0, float(time_seconds))
        except (TypeError, ValueError):
            t_val = 0.0

    clean_label = str(verified_misconception_label or "").strip().lower()
    has_verified_misc = bool(clean_label and clean_label != "unclassified")

    if is_correct:
        if clean_conf == "guess":
            return "possible_lucky_guess"
        if clean_conf in ("sure", "certain"):
            return "understood"
        return "unclassified"

    has_enough_baseline = (
        int(student_timed_count) >= 3
        and student_median_time is not None
        and float(student_median_time) >= 4.0
    )
    is_unusually_fast = (
        has_enough_baseline
        and t_val > 0.0
        and t_val <= max(2.0, float(student_median_time) * 0.45)
    )

    if clean_conf == "guess" and is_unusually_fast:
        return "careless_slip"

    if clean_conf in ("sure", "certain") and has_verified_misc:
        return "likely_misconception"

    if not has_verified_misc:
        if clean_conf == "guess":
            return "knowledge_gap"
        if not clean_conf and t_val > 0.0:
            return "knowledge_gap"
        return "unclassified"

    return "unclassified"


def get_credit_schedule(preset: str = "standard") -> dict[str, Any]:
    """Return a validated credit-schedule preset definition."""
    key = str(preset or "standard").strip().lower()
    return HINT_CREDIT_PRESETS.get(key, HINT_CREDIT_PRESETS["standard"])


def compute_awarded_credit(
    *,
    is_correct: bool,
    max_rung: int,
    credit_preset: str = "standard",
) -> float:
    """Compute awarded points using ONLY the highest hint rung opened (0.0 on wrong/blank)."""
    if not is_correct:
        return 0.0
    schedule = get_credit_schedule(credit_preset)["weights"]
    clamped = max(0, min(3, int(max_rung)))
    return float(schedule[clamped])


def build_next_step_feedback(
    *,
    is_correct: bool,
    is_unanswered: bool,
    max_rung: int,
    confidence: str | None = None,
    has_evidence: bool = False,
) -> str:
    """Return concise, supportive non-punitive learning feedback per question."""
    conf_lbl = str(confidence or "").strip().lower()
    if is_unanswered:
        return (
            "Skipped on this attempt. Review the course rationale below and try answering "
            "with a Rung 1 concept nudge on retake before guessing."
        )
    if not is_correct:
        if conf_lbl == "certain":
            return (
                "High-confidence mismatch — revisit the underlying rule in the cited passage "
                "below to clear up why this distractor seemed true."
                if has_evidence
                else "High-confidence mismatch — re-read the explanation closely to align your mental model."
            )
        return (
            "Needs another look — trace the highlighted reasoning and note why the correct option satisfies every constraint."
        )
    if max_rung == 0:
        if conf_lbl == "guess":
            return "Correct without hints on low confidence — glance at the rationale to turn this lucky guess into solid mastery."
        return "Independent mastery verified — answered accurately with zero hints needed."
    if max_rung == 1:
        return "Solved with a brief concept nudge (Rung 1) — practice recalling that trigger independently next pass."
    if max_rung == 2:
        return "Solved using the source passage clue (Rung 2) — summarize the core rule in your own words to lock it in."
    return "Solved after narrowing options (Rung 3) — revisit the passage and distractors so you can eliminate wrong ideas solo."


def evaluate_with_diagnostics(
    questions: Sequence[MCQItem | Mapping[str, Any]],
    answers: Mapping[int | str, str | None],
    *,
    diagnostics_by_qid: Mapping[int | str, Mapping[str, Any]] | None = None,
    credit_preset: str = "standard",
) -> tuple[ScoreResult, dict[str, Any]]:
    """Compute untouched raw `ScoreResult` plus hint-adjusted partial credit & diagnostic summary."""
    raw_res = evaluate(questions, answers)
    diag_lookup = diagnostics_by_qid or {}
    rungs_counts = {0: 0, 1: 0, 2: 0, 3: 0}
    total_credit = 0.0
    hints_opened_questions = 0
    per_q_diag: list[dict[str, Any]] = []

    for row in raw_res.per_question:
        qid = row.question_id
        d_raw = {}
        if qid is not None:
            d_raw = dict(diag_lookup.get(qid) or diag_lookup.get(str(qid)) or {})
        if not d_raw:
            d_raw = dict(diag_lookup.get(row.question_number) or diag_lookup.get(str(row.question_number)) or {})

        max_rung = max(0, min(3, int(d_raw.get("hint_level") or 0)))
        conf_val = d_raw.get("confidence")
        if conf_val not in ("guess", "sure", "certain"):
            conf_val = None
        time_sec = round(max(0.0, float(d_raw.get("time_seconds") or 0.0)), 2)

        credit = compute_awarded_credit(
            is_correct=row.is_correct,
            max_rung=max_rung,
            credit_preset=credit_preset,
        )
        total_credit += credit
        rungs_counts[max_rung] = rungs_counts.get(max_rung, 0) + 1
        if max_rung >= 1:
            hints_opened_questions += 1

        ev_quote = str(d_raw.get("evidence_quote") or "")
        per_q_diag.append(
            {
                "question_id": qid,
                "question_number": row.question_number,
                "hint_level": max_rung,
                "confidence": conf_val,
                "time_seconds": time_sec,
                "awarded_credit": round(credit, 2),
                "evidence_chunk_id": d_raw.get("evidence_chunk_id"),
                "evidence_quote": ev_quote,
                "evidence_locator": str(d_raw.get("evidence_locator") or ""),
                "next_step_feedback": build_next_step_feedback(
                    is_correct=row.is_correct,
                    is_unanswered=row.is_unanswered,
                    max_rung=max_rung,
                    confidence=conf_val,
                    has_evidence=bool(ev_quote),
                ),
            }
        )

    total_q = raw_res.total
    adj_points = round(total_credit, 2)
    adj_pct = round((adj_points / total_q) * 100.0, 1) if total_q > 0 else 0.0
    diag_summary = {
        "credit_preset": str(credit_preset or "standard"),
        "hint_adjusted_score": adj_points,
        "max_possible_points": float(total_q),
        "hint_adjusted_percentage": adj_pct,
        "hints_opened_questions": hints_opened_questions,
        "rungs_breakdown": rungs_counts,
        "per_question_diagnostics": per_q_diag,
    }
    return raw_res, diag_summary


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
    ]
    if attempt_details and attempt_details.get("has_diagnostics"):
        adj_pts = float(attempt_details.get("hint_adjusted_score", score_val))
        adj_pct = float(attempt_details.get("hint_adjusted_percentage", pct_val))
        preset_lbl = str(attempt_details.get("credit_preset") or "standard")
        lines.append(
            f"- **Hint-Adjusted Score:** {adj_pts:.2f} / {total_val} pts ({adj_pct:.1f}% · preset `{preset_lbl}`)"
        )
    lines.extend(
        [
            f"- **Attempted At:** {ts_val}",
            "",
            "---",
            "",
            "## Question-by-Question Review",
            "",
        ]
    )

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
                *(
                    [
                        f"- **Learning Signals:** Rung {int(item.get('hint_level') or 0)} opened · "
                        f"Awarded Credit: {float(item.get('awarded_credit', 1.0 if is_correct else 0.0)):.2f} pts"
                        + (f" · Confidence: {item['confidence']}" if item.get("confidence") else "")
                        + (f" · Time: {float(item.get('time_seconds') or 0.0):.1f}s" if item.get("time_seconds") else "")
                    ]
                    if "hint_level" in item
                    else []
                ),
                *(
                    [
                        f"- **Diagnostic Signal:** {get_error_signal_meta(item.get('error_class'))['label']}"
                        + (
                            f" · Pattern: `{item['misconception_label']}`"
                            if (
                                not is_correct
                                and not is_unanswered
                                and item.get("misconception_verified")
                                and item.get("misconception_label")
                                and str(item.get("misconception_label")) != "unclassified"
                            )
                            else ""
                        )
                    ]
                    if item.get("error_class") or item.get("misconception_verified")
                    else []
                ),
                *(
                    [f"- **Evidence Citation:** {item['evidence_locator']} — \"{item['evidence_quote']}\""]
                    if item.get("evidence_quote")
                    else []
                ),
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
