"""Feature 5: Adaptive Compass heuristic, next-question selector, stopping rule & Daily 5 spaced review.

Methodological Disclaimer (visible in UI & docs):
The Elo/Rasch-inspired concept mastery update in this module is a transparent,
bounded **learning-practice heuristic** for single-user formative feedback—NOT a
clinically or psychometrically calibrated IRT/CTT measurement.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import math
from pathlib import Path
from typing import Any

import config
import db
import scoring
from schemas import AdaptiveSessionRequest
from services.question_bank_import import stem_similarity
from services.retrieval_service import retrieve_chunks


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def compute_mastery_band(theta: float, raw_attempt_count: int) -> str:
    """Map `(ability_estimate, raw_attempt_count)` to an honest mastery band."""
    if int(raw_attempt_count) < 2:
        return "Building Baseline"
    if theta >= 0.85:
        return "Strong"
    if theta >= 0.70:
        return "Proficient"
    if theta >= 0.48:
        return "Developing"
    return "Needs Practice"


def compute_item_challenge(
    question: Mapping[str, Any],
    stats_row: Mapping[str, Any] | None = None,
    *,
    min_sample: int | None = None,
) -> tuple[float, bool]:
    """Return `(item_challenge_b, used_empirical_data)` cleanly.

    Empirical difficulty uses observed proportion incorrect (`(attempts - correct) / attempts`)
    when `attempt_count >= min_sample`; otherwise falls back conservatively to declared difficulty.
    """
    thresh = min_sample if min_sample is not None else config.get_item_health_min_sample()
    if stats_row is not None and int(stats_row.get("attempt_count") or 0) >= thresh:
        emp = stats_row.get("empirical_difficulty")
        if emp is not None:
            return _clamp(float(emp), 0.15, 0.85), True
    diff = str(question.get("difficulty") or "Easy").strip()
    return (0.55 if diff == "Medium" else 0.35), False


def expected_success_probability(theta: float, challenge_b: float) -> float:
    """Logistic Elo/Rasch expected success probability `P(correct | theta, b)`."""
    z = _clamp(4.0 * (float(theta) - float(challenge_b)), -8.0, 8.0)
    return 1.0 / (1.0 + math.exp(-z))


def update_concept_mastery_estimate(
    *,
    student_name: str,
    subject: str,
    concept: str,
    is_correct: bool,
    confidence: str | None = None,
    hint_level: int = 0,
    time_seconds: float | None = None,
    item_challenge: float = 0.45,
    credit_preset: str = "standard",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Apply one bounded Elo/Rasch-inspired mastery update and persist raw + hint credit separately."""
    params = config.get_adaptive_params()
    mastery_map = db.get_student_mastery_map(student_name, subject=subject, db_path=db_path)
    cur = mastery_map.get((subject, concept)) or mastery_map.get((subject, concept.strip()))

    theta_before = float(cur["ability_estimate"]) if cur else float(params["initial_theta"])
    prev_attempts = int(cur["raw_attempt_count"]) if cur else 0

    clean_conf = str(confidence or "").strip().lower()
    if clean_conf not in ("guess", "sure", "certain"):
        clean_conf = ""
    lvl = max(0, min(3, int(hint_level or 0)))

    awarded_credit = scoring.compute_awarded_credit(
        is_correct=bool(is_correct),
        max_rung=lvl,
        credit_preset=credit_preset,
    )

    p_exp = expected_success_probability(theta_before, item_challenge)
    target_outcome = 1.0 if is_correct else 0.0
    residual = target_outcome - p_exp

    if is_correct:
        if clean_conf == "guess":
            # Lucky guess gets a smaller positive update regardless of raw outcome
            k_gain = float(params["k_lucky_guess"])
        else:
            # Correct without hints improves more than correct with multiple hints
            hint_factor = max(0.25, 1.0 - float(params["hint_decay_per_rung"]) * lvl)
            k_gain = float(params["k_correct_direct"]) * hint_factor
    else:
        if clean_conf in ("sure", "certain"):
            # Confident wrong answer signals a likely misconception -> stronger downward adjustment
            k_gain = float(params["k_confident_wrong"])
        else:
            # Uncertain / low confidence error -> milder downward adjustment
            k_gain = float(params["k_uncertain_wrong"])

    # Time is strictly a small weak secondary modifier, never sole definition of ability.
    time_nudge = 0.0
    if is_correct and clean_conf in ("sure", "certain") and lvl == 0 and time_seconds is not None:
        t_val = float(time_seconds)
        if 2.0 <= t_val <= 30.0:
            time_nudge = float(params["time_bonus_max"])

    raw_delta = k_gain * residual + time_nudge
    if is_correct and raw_delta < 0.005:
        raw_delta = 0.005
    if (not is_correct) and raw_delta > -0.005:
        raw_delta = -0.005

    bounded_delta = _clamp(
        raw_delta,
        -float(params["max_step_delta"]),
        float(params["max_step_delta"]),
    )
    theta_after = _clamp(
        theta_before + bounded_delta,
        float(params["min_theta"]),
        float(params["max_theta"]),
    )
    actual_delta = round(theta_after - theta_before, 4)
    new_attempts = prev_attempts + 1
    band = compute_mastery_band(theta_after, new_attempts)

    saved = db.upsert_student_concept_mastery(
        student_name=student_name,
        subject=subject,
        concept=concept,
        ability_estimate=theta_after,
        mastery_band=band,
        raw_correct_delta=1 if is_correct else 0,
        raw_attempt_delta=1,
        hint_credit_delta=awarded_credit,
        last_delta=actual_delta,
        db_path=db_path,
    )
    return {
        "theta_before": round(theta_before, 4),
        "theta_after": round(theta_after, 4),
        "delta": actual_delta,
        "mastery_band": band,
        "raw_attempt_count": new_attempts,
        "raw_correct_count": int(saved.get("raw_correct_count") or (1 if is_correct else 0)),
        "hint_adjusted_credit_sum": float(saved.get("hint_adjusted_credit_sum") or awarded_credit),
        "awarded_credit": round(awarded_credit, 2),
        "expected_success": round(p_exp, 3),
    }


def list_eligible_adaptive_questions(
    *,
    subject: str,
    concepts: Sequence[str] = (),
    exclude_question_ids: set[int] | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return ONLY published & faculty-approved, non-retired questions in selected scope."""
    rows = db.get_question_bank(subject=subject, db_path=db_path)
    excluded = set(int(x) for x in (exclude_question_ids or set()))
    concept_filter = {c.strip().lower() for c in concepts if c.strip()}
    eligible: list[dict[str, Any]] = []
    for r in rows:
        qid = int(r["question_id"])
        if qid in excluded:
            continue
        if bool(r.get("is_retired")):
            continue
        if str(r.get("review_status") or "") != "approved":
            continue
        if str(r.get("workflow_status") or "") not in ("published", "bank"):
            continue
        c_lbl = str(r.get("concept") or r.get("topic") or "").strip()
        if concept_filter and c_lbl.lower() not in concept_filter:
            continue
        eligible.append(r)
    return eligible


def get_student_concept_diagnostic_signals(
    student_name: str,
    subject: str,
    *,
    db_path: str | Path | None = None,
) -> dict[str, dict[str, int]]:
    """Summarize recent student diagnostic signals (misses & guesses) per concept."""
    init_res = db.get_student_study_snapshot(student_name, db_path=db_path)
    signals: dict[str, dict[str, int]] = {}
    for c_row in init_res.get("concepts_to_revisit") or []:
        if str(c_row.get("subject")) != subject:
            continue
        c_name = str(c_row.get("concept") or "")
        signals[c_name] = {
            "missed": int(c_row.get("missed") or 0),
            "total": int(c_row.get("total") or 0),
        }
    return signals


def select_next_adaptive_question(
    *,
    student_name: str,
    subject: str,
    concepts: Sequence[str] = (),
    seen_question_ids: Sequence[int] = (),
    seen_stems: Sequence[str] = (),
    session_concepts_history: Sequence[str] = (),
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Pick the next approved unseen question balancing weak concepts & ~70% challenge fit."""
    seen_set = {int(q) for q in seen_question_ids}
    eligible = list_eligible_adaptive_questions(
        subject=subject,
        concepts=concepts,
        exclude_question_ids=seen_set,
        db_path=db_path,
    )
    if not eligible:
        return None

    params = config.get_adaptive_params()
    target_p = float(params["target_success_p"])
    mastery_map = db.get_student_mastery_map(student_name, subject=subject, db_path=db_path)
    diag_signals = get_student_concept_diagnostic_signals(student_name, subject, db_path=db_path)
    stats_rows = db.get_all_question_item_stats(subject=subject, db_path=db_path)
    stats_by_qid = {int(r["question_id"]): r for r in stats_rows}

    session_cnts = Counter(session_concepts_history)
    last_concept = session_concepts_history[-1] if session_concepts_history else None
    avail_concepts = sorted({str(q.get("concept") or q.get("topic") or subject) for q in eligible})

    def _concept_priority(c_lbl: str) -> tuple[float, int, float, int]:
        m_row = mastery_map.get((subject, c_lbl))
        theta_c = float(m_row["ability_estimate"]) if m_row else float(params["initial_theta"])
        attempts_c = int(m_row["raw_attempt_count"]) if m_row else 0
        recent_misses = diag_signals.get(c_lbl, {}).get("missed", 0)
        # Rotate away from immediate repeat when alternatives exist so learner isn't trapped
        avoid_repeat_penalty = 1 if (last_concept == c_lbl and len(avail_concepts) > 1) else 0
        # Balance session frequency first across multi-concept sessions, then weakness (-misses, theta)
        session_freq = session_cnts.get(c_lbl, 0)
        weakness_score = theta_c - (0.06 * min(recent_misses, 3))
        return (
            float(avoid_repeat_penalty),
            session_freq,
            round(weakness_score, 4),
            attempts_c,
        )

    avail_concepts.sort(key=_concept_priority)
    chosen_concept = avail_concepts[0]
    concept_pool = [
        q for q in eligible if str(q.get("concept") or q.get("topic") or subject) == chosen_concept
    ]

    m_chosen = mastery_map.get((subject, chosen_concept))
    theta_target = float(m_chosen["ability_estimate"]) if m_chosen else float(params["initial_theta"])
    attempts_chosen = int(m_chosen["raw_attempt_count"]) if m_chosen else 0
    band_chosen = compute_mastery_band(theta_target, attempts_chosen)

    def _question_score(q: Mapping[str, Any]) -> tuple[int, float, int, int]:
        qid = int(q["question_id"])
        st_row = stats_by_qid.get(qid)
        challenge_b, used_emp = compute_item_challenge(q, st_row)
        p_exp = expected_success_probability(theta_target, challenge_b)
        p_dist = abs(p_exp - target_p)
        # Prefer isomorphic / distinct wording rather than near-duplicate stems seen this session
        max_sim = max((stem_similarity(str(q["question_text"]), s) for s in seen_stems), default=0.0)
        near_dup_seen = 1 if max_sim >= 0.85 else 0
        is_revision_ver = 0 if q.get("supersedes_question_id") else 1
        return (near_dup_seen, round(p_dist, 4), is_revision_ver, -qid if used_emp else qid)

    concept_pool.sort(key=_question_score)
    picked = dict(concept_pool[0])
    picked_qid = int(picked["question_id"])
    challenge_b, used_emp = compute_item_challenge(picked, stats_by_qid.get(picked_qid))
    p_exp = expected_success_probability(theta_target, challenge_b)

    recent_misses = diag_signals.get(chosen_concept, {}).get("missed", 0)
    if attempts_chosen < 2 and recent_misses == 0:
        reason = (
            f"Chosen to build your baseline in '{chosen_concept}' using a {picked['difficulty']} "
            f"question (empirical stats sparse; using faculty difficulty)."
        )
    elif recent_misses > 0 or theta_target < 0.52:
        reason = (
            f"Chosen because your recent answers suggest '{chosen_concept}' benefits from another "
            f"targeted practice question at an appropriate challenge."
        )
    elif len(avail_concepts) > 1 and session_cnts.get(chosen_concept, 0) == 0:
        reason = (
            f"Chosen to balance coverage across concepts while targeting ~{round(p_exp * 100)}% expected "
            f"success in '{chosen_concept}'."
        )
    else:
        basis_txt = "empirical item challenge" if used_emp else "faculty difficulty"
        reason = (
            f"Chosen for '{chosen_concept}' ({band_chosen}) using {basis_txt} to match ~70% target challenge."
        )

    return {
        "question": picked,
        "concept": chosen_concept,
        "theta_before": round(theta_target, 4),
        "mastery_band": band_chosen,
        "item_challenge": round(challenge_b, 3),
        "used_empirical_difficulty": used_emp,
        "expected_success": round(p_exp, 3),
        "selection_reason": reason,
    }


def evaluate_adaptive_stopping(
    session_data: Mapping[str, Any],
    *,
    available_remaining_count: int,
) -> dict[str, Any]:
    """Evaluate target completion and optional conservative stabilization early-stop prompt."""
    answered = int(session_data.get("answered_count") or 0)
    target = int(session_data.get("target_length") or 5)
    items = list(session_data.get("items") or [])
    params = config.get_adaptive_params()
    min_stable = int(params["stability_min_items"])
    band_delta = float(params["stability_band_delta"])

    if answered >= target:
        return {
            "must_stop": True,
            "reason": f"Reached target length ({answered} / {target} questions completed).",
            "suggest_early_stop": False,
            "remaining": 0,
        }
    if available_remaining_count <= 0:
        return {
            "must_stop": True,
            "reason": "All published faculty-approved questions matching your selected concepts have been practiced.",
            "suggest_early_stop": False,
            "remaining": 0,
        }

    suggest_early = False
    early_msg = ""
    if answered >= min_stable and len(items) >= 3:
        last_three = items[-3:]
        deltas = [abs(float(x["theta_after"]) - float(x["theta_before"])) for x in last_three]
        latest_thetas = [float(x["theta_after"]) for x in last_three]
        if all(d <= band_delta for d in deltas) and (sum(latest_thetas) / len(latest_thetas)) >= 0.75:
            suggest_early = True
            early_msg = (
                f"Your recent {len(last_three)} answers show steady proficient stability ({answered}/{target} completed). "
                "You can keep going for the full target or end your session early."
            )

    return {
        "must_stop": False,
        "reason": "",
        "suggest_early_stop": suggest_early,
        "early_stop_message": early_msg,
        "remaining": max(0, target - answered),
    }


def build_concept_mastery_path(
    *,
    student_name: str,
    subject: str,
    concept: str,
    auto_schedule_daily5: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Recommend a Course Brain micro-lesson, up to 3 approved questions & schedule Daily 5."""
    retrieval = retrieve_chunks(
        f"{subject} {concept}",
        subject=subject,
        top_k=2,
        force_offline=True,
        db_path=db_path,
    )
    micro_lesson: dict[str, Any] | None = None
    if retrieval.hits:
        h0 = retrieval.hits[0]
        micro_lesson = {
            "chunk_id": int(h0.chunk_id),
            "original_filename": str(h0.original_filename),
            "source_locator": str(h0.source_locator),
            "excerpt": " ".join(str(h0.content).split())[:420],
        }

    eligible = list_eligible_adaptive_questions(
        subject=subject,
        concepts=[concept],
        db_path=db_path,
    )
    if not eligible:
        eligible = list_eligible_adaptive_questions(subject=subject, db_path=db_path)

    selected_practice = eligible[:3]
    scheduled_ids: list[int] = []
    if auto_schedule_daily5:
        for pq in selected_practice:
            sid = db.schedule_review_item(
                student_name=student_name,
                question_id=int(pq["question_id"]),
                subject=subject,
                concept=str(pq.get("concept") or concept),
                due_offset_days=0.0,
                interval_days=1.0,
                status="due",
                db_path=db_path,
            )
            scheduled_ids.append(sid)

    return {
        "subject": subject,
        "concept": concept,
        "micro_lesson": micro_lesson,
        "practice_questions": selected_practice,
        "scheduled_review_ids": scheduled_ids,
    }


def answer_daily5_review_item(
    *,
    student_name: str,
    review_item: Mapping[str, Any],
    selected_option: str,
    hint_level: int = 0,
    confidence: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Grade one Daily 5 item, update spaced interval, and update student concept mastery."""
    sel = str(selected_option).strip().upper()
    corr = str(review_item["correct_option"]).strip().upper()
    is_corr = sel == corr
    prev_interval = float(review_item.get("interval_days") or 1.0)
    prev_reps = int(review_item.get("repetition_count") or 0)

    if is_corr:
        # Simple documented spaced schedule: 1d -> 2d/3d -> 6d -> 12d (attenuated if hints opened)
        factor = 2.0 if int(hint_level or 0) == 0 else 1.4
        new_interval = round(min(30.0, max(1.0, prev_interval * factor)), 1)
        new_reps = prev_reps + 1
        new_status = "pending"
    else:
        # Missed review stays due soon on 1-day interval for focused reinforcement
        new_interval = 1.0
        new_reps = 0
        new_status = "due"

    updated_sched = db.update_review_schedule_after_answer(
        schedule_id=int(review_item["schedule_id"]),
        new_interval_days=new_interval,
        new_rep_count=new_reps,
        new_status=new_status,
        db_path=db_path,
    )
    mastery_upd = update_concept_mastery_estimate(
        student_name=student_name,
        subject=str(review_item["subject"]),
        concept=str(review_item.get("concept") or review_item["topic"]),
        is_correct=is_corr,
        confidence=confidence,
        hint_level=hint_level,
        item_challenge=0.45,
        db_path=db_path,
    )
    return {
        "is_correct": is_corr,
        "correct_option": corr,
        "selected_option": sel,
        "explanation": str(review_item.get("explanation") or ""),
        "new_interval_days": new_interval,
        "next_due_at_local": updated_sched.get("next_due_at_local", ""),
        "mastery_update": mastery_upd,
    }


def find_unseen_retake_alternatives(
    student_name: str,
    quiz_id: int,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Check whether published approved unseen alternative questions exist in the same subject/topic."""
    quiz = db.get_quiz_with_questions(quiz_id, db_path=db_path, published_only=True)
    if not quiz:
        return {"has_alternatives": False, "alternatives": [], "message": "Quiz not found."}

    current_qids = {int(q["question_id"]) for q in quiz["questions"]}
    current_stems = [str(q["question_text"]) for q in quiz["questions"]]
    past_attempts = db.get_student_attempts(student_name, db_path=db_path)
    seen_qids = set(current_qids)
    for att in past_attempts:
        det = db.get_attempt_details(int(att["attempt_id"]), db_path=db_path)
        if det:
            for pq in det.get("per_question") or []:
                seen_qids.add(int(pq["question_id"]))

    pool = list_eligible_adaptive_questions(
        subject=str(quiz["subject"]),
        concepts=[str(quiz["topic"])],
        exclude_question_ids=seen_qids,
        db_path=db_path,
    )
    if not pool:
        pool = list_eligible_adaptive_questions(
            subject=str(quiz["subject"]),
            exclude_question_ids=seen_qids,
            db_path=db_path,
        )

    # Prefer unseen questions covering the topic / isomorphic equivalents without repeating identical stems
    filtered = [
        p
        for p in pool
        if max((stem_similarity(str(p["question_text"]), st_txt) for st_txt in current_stems), default=0.0) < 0.85
    ][: len(current_qids)]

    if filtered:
        return {
            "has_alternatives": True,
            "alternatives": filtered,
            "message": f"Found {len(filtered)} approved unseen question(s) in {quiz['subject']} — launch Adaptive Practice with these fresh variants or retake normally.",
        }
    return {
        "has_alternatives": False,
        "alternatives": [],
        "message": f"No approved unseen alternative exists yet for {quiz['subject']} — offering standard retake cleanly without inventing variants.",
    }
