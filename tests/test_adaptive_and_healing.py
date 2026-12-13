"""Tests for Feature 5: Adaptive Compass, Daily 5, Empirical Item Health, Self-Healing Bank & Galaxy Feedback Loop."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

import db
import schemas
from mock_bank import generate_mock_quiz
from services.adaptive_service import (
    answer_daily5_review_item,
    build_concept_mastery_path,
    evaluate_adaptive_stopping,
    find_unseen_retake_alternatives,
    list_eligible_adaptive_questions,
    select_next_adaptive_question,
    update_concept_mastery_estimate,
)
from services.document_ingestion import ingest_course_material
from services.item_health_service import (
    approve_repair_proposal,
    generate_repair_proposal,
    recompute_all_item_stats,
    resolve_proposal_non_approved,
)
from services.knowledge_galaxy import build_knowledge_galaxy, fill_syllabus_gap

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _seed_published_subject(subject: str, topics: tuple[str, str], count: int = 5) -> list[int]:
    quiz_ids: list[int] = []
    for idx, top in enumerate(topics):
        req = schemas.QuizRequest(subject=subject, topic=top, difficulty="Easy" if idx == 0 else "Medium", num_questions=count)
        payload, _ = generate_mock_quiz(req, seed=200 + idx)
        qid = db.save_quiz(payload, meta={"mode": "MOCK_MODE"}, intelligence_items=[{"concept": top} for _ in payload.questions])
        quiz_ids.append(qid)
    return quiz_ids


def test_adaptive_heuristic_bounds_hint_confidence_and_student_isolation() -> None:
    db.init_course_brain_db()

    # Compare direct correct vs hint-assisted vs lucky guess for separate isolated students
    u_direct = update_concept_mastery_estimate(
        student_name="Alice Student",
        subject="Operating Systems",
        concept="Deadlocks",
        is_correct=True,
        confidence="sure",
        hint_level=0,
        time_seconds=12.0,
    )
    u_hint = update_concept_mastery_estimate(
        student_name="Bob Student",
        subject="Operating Systems",
        concept="Deadlocks",
        is_correct=True,
        confidence="sure",
        hint_level=3,
        time_seconds=12.0,
    )
    u_guess = update_concept_mastery_estimate(
        student_name="Cara Student",
        subject="Operating Systems",
        concept="Deadlocks",
        is_correct=True,
        confidence="guess",
        hint_level=0,
        time_seconds=12.0,
    )
    assert u_direct["delta"] > u_hint["delta"] > 0.0
    assert u_direct["delta"] > u_guess["delta"] > 0.0
    # 1st attempt stays honestly at "Building Baseline"
    assert u_direct["mastery_band"] == "Building Baseline"
    assert u_direct["raw_attempt_count"] == 1
    assert u_hint["awarded_credit"] == 0.25

    # Compare confident wrong vs uncertain wrong
    w_conf = update_concept_mastery_estimate(
        student_name="Alice Student",
        subject="SQL Fundamentals",
        concept="Joins",
        is_correct=False,
        confidence="certain",
        hint_level=0,
    )
    w_unc = update_concept_mastery_estimate(
        student_name="Bob Student",
        subject="SQL Fundamentals",
        concept="Joins",
        is_correct=False,
        confidence="guess",
        hint_level=0,
    )
    assert w_conf["delta"] < w_unc["delta"] < 0.0

    # Student & concept isolation
    assert db.get_student_mastery_map("Alice Student") != db.get_student_mastery_map("Bob Student")
    assert ("SQL Fundamentals", "Joins") not in db.get_student_mastery_map("Cara Student")

    # Bounded clamp checks across extreme streaks (never jumps past [0.05, 0.95] or max step delta)
    for _ in range(25):
        step = update_concept_mastery_estimate(
            student_name="Stress Learner",
            subject="Python Basics",
            concept="Loops",
            is_correct=True,
            confidence="certain",
            hint_level=0,
        )
        assert abs(step["delta"]) <= 0.16 + 1e-6
        assert 0.05 <= step["theta_after"] <= 0.95


def test_adaptive_selection_no_repeats_draft_exclusion_and_stopping_rule() -> None:
    db.init_course_brain_db()
    _seed_published_subject("Operating Systems", ("Processes", "Deadlocks"), count=5)

    # Also add an UNAPPROVED draft quiz in OS -> MUST NOT enter adaptive pool
    draft_req = schemas.QuizRequest(subject="Operating Systems", topic="Draft Hidden", difficulty="Easy", num_questions=5)
    draft_pay, _ = generate_mock_quiz(draft_req, seed=303)
    db.save_quiz(draft_pay, meta={"mode": "MOCK_MODE"}, workflow_status="draft", intelligence_items=[{"concept": "Draft Hidden"} for _ in draft_pay.questions])

    eligible = list_eligible_adaptive_questions(subject="Operating Systems")
    assert len(eligible) == 10
    assert all(q["concept"] != "Draft Hidden" for q in eligible)

    # Seed low mastery on Deadlocks -> selector must target Deadlocks first & explain reason clearly
    update_concept_mastery_estimate(
        student_name="Rohan Verma",
        subject="Operating Systems",
        concept="Deadlocks",
        is_correct=False,
        confidence="certain",
    )
    seen: list[int] = []
    seen_stems: list[str] = []
    hist: list[str] = []
    for _step in range(6):
        pick = select_next_adaptive_question(
            student_name="Rohan Verma",
            subject="Operating Systems",
            seen_question_ids=seen,
            seen_stems=seen_stems,
            session_concepts_history=hist,
        )
        assert pick is not None
        qid = int(pick["question"]["question_id"])
        assert qid not in seen
        assert len(pick["selection_reason"]) >= 15
        seen.append(qid)
        seen_stems.append(str(pick["question"]["question_text"]))
        hist.append(str(pick["concept"]))

    # Concept balancing should cover both Processes and Deadlocks across 6 steps
    assert set(hist) == {"Processes", "Deadlocks"}
    assert hist[0] == "Deadlocks"

    # Stopping rule checks target completion & early stabilization hint
    fake_stable_session = {
        "answered_count": 4,
        "target_length": 10,
        "items": [
            {"theta_before": 0.78, "theta_after": 0.80},
            {"theta_before": 0.80, "theta_after": 0.82},
            {"theta_before": 0.82, "theta_after": 0.83},
            {"theta_before": 0.83, "theta_after": 0.84},
        ],
    }
    stop_res = evaluate_adaptive_stopping(fake_stable_session, available_remaining_count=6)
    assert stop_res["must_stop"] is False
    assert stop_res["suggest_early_stop"] is True
    assert stop_res["remaining"] == 6

    target_done = evaluate_adaptive_stopping({"answered_count": 5, "target_length": 5, "items": []}, available_remaining_count=5)
    assert target_done["must_stop"] is True


def test_mastery_path_daily5_empty_due_and_retake_alternatives() -> None:
    db.init_course_brain_db()
    qids = _seed_published_subject("SQL Fundamentals", ("Joins", "Indexes"), count=5)

    # Empty schedule never invents fake Daily 5 tasks
    assert db.get_due_daily5_items("Meera Nair") == []

    # Build Mastery Path for weak SQL concept -> finds up to 3 practice items & schedules due Daily 5
    path = build_concept_mastery_path(student_name="Meera Nair", subject="SQL Fundamentals", concept="Joins", auto_schedule_daily5=True)
    assert 1 <= len(path["practice_questions"]) <= 3
    due = db.get_due_daily5_items("Meera Nair", limit=5, include_upcoming=False)
    assert len(due) == len(path["scheduled_review_ids"])

    # Answer first due item correctly -> moves next_due_at into future & drops from due list
    first_due = due[0]
    rev_res = answer_daily5_review_item(
        student_name="Meera Nair",
        review_item=first_due,
        selected_option=str(first_due["correct_option"]),
        confidence="sure",
    )
    assert rev_res["is_correct"] is True
    assert rev_res["new_interval_days"] >= 2.0
    due_after = db.get_due_daily5_items("Meera Nair", limit=5, include_upcoming=False)
    assert all(d["schedule_id"] != first_due["schedule_id"] for d in due_after)

    # Answering second due item WRONG keeps it due on 1.0d
    if len(due) > 1:
        second = due[1]
        wrong_opt = next(o for o in ("A", "B", "C", "D") if o != second["correct_option"])
        wrong_res = answer_daily5_review_item(
            student_name="Meera Nair",
            review_item=second,
            selected_option=wrong_opt,
            confidence="certain",
        )
        assert wrong_res["is_correct"] is False
        assert wrong_res["new_interval_days"] == 1.0

    # Retake helper detects unseen approved same-subject items from quiz 2 when quiz 1 was attempted
    retake_has = find_unseen_retake_alternatives("Meera Nair", qids[0])
    assert retake_has["has_alternatives"] is True

    # Student isolation: Aarav Sharma has 0 due Daily 5 items
    assert db.get_due_daily5_items("Aarav Sharma") == []


def test_item_health_thresholds_dead_distractor_miskey_caution_and_immutable_repair() -> None:
    db.init_course_brain_db()
    quiz_ids = _seed_published_subject("Data Structures", ("Heaps & Hashing", "Trees"), count=5)
    quiz = db.get_quiz_with_questions(quiz_ids[0])
    assert quiz is not None
    qs = quiz["questions"]
    q0 = qs[0]  # Hard-but-fair item test
    q1 = qs[1]  # Dead-distractor & Mis-key test

    # With < 5 attempts: needs_more_data & NO spurious dead distractor or miskey flags
    for s_idx in range(3):
        ans = {int(q["question_id"]): q["correct_option"] for q in qs}
        db.save_attempt(quiz_ids[0], f"Sparse User {s_idx}", ans)

    recompute_all_item_stats(min_sample=5, disc_min_sample=6)
    sparse_stats = {int(r["question_id"]): r for r in db.get_all_question_item_stats()}
    assert "needs_more_data" in sparse_stats[int(q0["question_id"])]["health_flags"]
    assert sparse_stats[int(q0["question_id"])]["empirical_difficulty"] is None
    assert sparse_stats[int(q0["question_id"])]["discrimination_estimate"] is None
    assert sparse_stats[int(q0["question_id"])]["suspected_miskey"] is False

    # Construct clear deterministic 8-student cohort to test:
    # - Q0: hard question (6/8 get it wrong, YET top quiz scorers get Q0 RIGHT -> positive r_pb -> NOT miskey!)
    # - Q1: mis-keyed pattern + dead distractor (6 high scorers pick wrong_1, 2 low scorers pick correct -> r_pb < -0.15 AND wrong_1 > correct -> suspected_miskey = True; wrong_2 = 0 choices -> dead_distractor!)
    q1_corr = str(q1["correct_option"])
    q1_wrongs = [o for o in ("A", "B", "C", "D") if o != q1_corr]
    q1_trap = q1_wrongs[0]
    q0_corr = str(q0["correct_option"])
    q0_wrong = next(o for o in ("A", "B", "C", "D") if o != q0_corr)

    # First remove sparse attempts cleanly via fresh test DB or new quiz 2 for exact stats isolation
    q2_data = db.get_quiz_with_questions(quiz_ids[1])
    assert q2_data is not None
    q2s = q2_data["questions"]
    t_q0, t_q1 = q2s[0], q2s[1]
    t0_c = str(t_q0["correct_option"])
    t0_w = next(o for o in ("A", "B", "C", "D") if o != t0_c)
    t1_c = str(t_q1["correct_option"])
    t1_w1, _t1_w2, _t1_w3 = [o for o in ("A", "B", "C", "D") if o != t1_c]

    for i in range(8):
        is_high_scorer = i < 6
        ans_map: dict[int, str | None] = {}
        for j, item_q in enumerate(q2s):
            jid = int(item_q["question_id"])
            if j == 0:
                # Top 2 get it right, bottom 6 wrong (75% wrong = hard item, positive discrimination!)
                ans_map[jid] = t0_c if i < 2 else t0_w
            elif j == 1:
                # Top 6 scorers pick trap t1_w1, bottom 2 pick t1_c -> inverted discrimination + dominant wrong option
                ans_map[jid] = t1_w1 if is_high_scorer else t1_c
            else:
                # Rest of quiz drives high vs low total score cleanly
                ans_map[jid] = item_q["correct_option"] if is_high_scorer else next(o for o in ("A", "B", "C", "D") if o != item_q["correct_option"])
        db.save_attempt(quiz_ids[1], f"Psychometric Cohort {i}", ans_map)

    # Historical attempt on t_q1 before repair
    hist_attempt_id = db.save_attempt(
        quiz_ids[1],
        "Legacy Learner",
        {int(q["question_id"]): q["correct_option"] for q in q2s},
    )
    orig_snapshot = dict(t_q1)

    recompute_all_item_stats(min_sample=5, disc_min_sample=6)
    stats_map = {int(r["question_id"]): r for r in db.get_all_question_item_stats()}
    s_hard = stats_map[int(t_q0["question_id"])]
    s_trap = stats_map[int(t_q1["question_id"])]

    # Difficult item MUST NOT falsely flag suspected_miskey when discrimination is positive
    assert s_hard["empirical_difficulty"] > 0.65
    assert "difficulty_mismatch" in s_hard["health_flags"] or "dead_distractor" in s_hard["health_flags"]
    assert s_hard["suspected_miskey"] is False

    # Trap item triggers dead_distractor AND possible_key_issue WITHOUT auto-changing stored correct_option
    assert s_trap["suspected_miskey"] is True
    assert "possible_key_issue" in s_trap["health_flags"]
    assert "dead_distractor" in s_trap["health_flags"]
    assert len(s_trap["dead_distractors"]) >= 2

    # Generate repair proposal -> MUST NOT alter source question or key automatically
    prop = generate_repair_proposal(int(t_q1["question_id"]), force_mock=True)
    assert prop["status"] == "pending"
    assert prop["proposed_correct_option"] == t1_c

    # Faculty approves modified revision -> creates NEW immutable question version, retires old cleanly
    app_res = approve_repair_proposal(
        int(prop["proposal_id"]),
        edited_fields={
            "question_text": "Clarified revised binary tree traversal stem replacing ambiguous phrasing?",
            "option_a": t_q1["option_a"],
            "option_b": t_q1["option_b"],
            "option_c": t_q1["option_c"],
            "option_d": t_q1["option_d"],
            "correct_option": t1_c,
            "explanation": "Clarified approved explanation addressing distractors.",
        },
        retire_original=True,
    )
    new_qid = int(app_res["new_question_id"])
    assert new_qid != int(t_q1["question_id"])

    # CRITICAL INVARIANT: Historical attempt STILL renders exact original stem and exact original key!
    legacy_det = db.get_attempt_details(hist_attempt_id)
    assert legacy_det is not None
    old_row = next(pq for pq in legacy_det["per_question"] if int(pq["question_id"]) == int(t_q1["question_id"]))
    assert old_row["question_text"] == orig_snapshot["question_text"]
    assert old_row["correct_option"] == orig_snapshot["correct_option"]

    # Retired old question is excluded from future Adaptive Practice while new approved version is eligible!
    elig_ids = {int(q["question_id"]) for q in list_eligible_adaptive_questions(subject="Data Structures")}
    assert int(t_q1["question_id"]) not in elig_ids
    assert new_qid in elig_ids

    # Non-approved snooze check
    p2 = generate_repair_proposal(int(t_q0["question_id"]), force_mock=True)
    snz = resolve_proposal_non_approved(int(p2["proposal_id"]), action="snooze", reviewer_note="Check next week")
    assert snz is not None and snz["status"] == "snoozed"


def test_galaxy_coverage_feedback_loop_on_approved_question() -> None:
    db.init_course_brain_db()
    ingest_course_material(
        filename="semaphores_notes.md",
        raw_bytes=(
            "# Counting Semaphores\n\n"
            "A counting semaphore maintains a non-negative integer value and supports atomic wait and signal "
            "operations to coordinate bounded resource pools across concurrent threads."
        ).encode("utf-8"),
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    vm_before = build_knowledge_galaxy(subject_filter="Operating Systems", force_offline_embeddings=True)
    assert len(vm_before.untested_zones) >= 1

    # Draft generation leaves untested zone untouched until explicit approval
    gap_res = fill_syllabus_gap(
        subject="Operating Systems",
        topic="Counting Semaphores",
        difficulty="Easy",
        num_questions=5,
        force_mock=True,
        force_offline_embeddings=True,
    )
    assert gap_res.refused is False
    vm_draft = build_knowledge_galaxy(subject_filter="Operating Systems", force_offline_embeddings=True)
    assert len(vm_draft.untested_zones) >= 1

    # Approve evidence-backed draft questions -> untested zone transitions to covered + logged!
    for q in gap_res.generated_questions:
        db.approve_question(int(q["question_id"]), actor="faculty")

    vm_after = build_knowledge_galaxy(subject_filter="Operating Systems", force_offline_embeddings=True)
    assert len(vm_after.untested_zones) == 0
    assert len(vm_after.coverage_history) >= 5
    assert vm_after.coverage_history[0]["source_filename"] == "semaphores_notes.md"


def test_end_to_end_adaptive_session_then_faculty_bank_health_approval_apptest() -> None:
    db.init_course_brain_db()
    quiz_ids = _seed_published_subject("Python Basics", ("Variables & Scope", "Lists & Slices"), count=5)
    quiz = db.get_quiz_with_questions(quiz_ids[0])
    assert quiz is not None
    qs = quiz["questions"]
    target_q = qs[0]
    t_corr = str(target_q["correct_option"])
    t_trap = next(o for o in ("A", "B", "C", "D") if o != t_corr)

    # Seed historical attempt cleanly
    hist_aid = db.save_attempt(
        quiz_ids[0],
        "Aarav Sharma",
        {int(q["question_id"]): q["correct_option"] for q in qs},
    )
    # Create skewed empirical cohort on quiz 0 question 0 so Bank Health flags it clearly
    for idx in range(6):
        is_top = idx < 4
        ans = {
            int(q["question_id"]): (t_trap if (idx < 4 and i == 0) else (t_corr if i == 0 else (q["correct_option"] if is_top else next(o for o in ("A", "B", "C", "D") if o != q["correct_option"]))))
            for i, q in enumerate(qs)
        }
        db.save_attempt(quiz_ids[0], f"Cohort Tester {idx}", ans)

    # 1. Student Portal -> Adaptive Practice (Target 5 -> complete all 5 questions in UI!)
    at_stu = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_stu.session_state["active_role"] = "student"
    at_stu.session_state["current_student"] = "Aarav Sharma"
    at_stu.session_state["active_workspace"] = "Adaptive Practice"
    at_stu.session_state["workspace"] = "Adaptive Practice"
    at_stu.run()
    assert not at_stu.exception
    assert "Configure Adaptive Session" in "\n".join(m.value for m in at_stu.markdown)

    at_stu.button("adapt_start_btn").click()
    at_stu.run()
    assert not at_stu.exception
    assert "Adaptive Compass" in "\n".join(m.value for m in at_stu.markdown)

    # Answer 5 adaptive questions sequentially cleanly
    for _step in range(5):
        md_cur = "\n".join(m.value for m in at_stu.markdown)
        if "Adaptive Practice Summary" in md_cur:
            break
        radio_el = next(el for el in at_stu.radio if str(getattr(el, "key", "")).startswith("adapt_radio_"))
        next_btn = next(el for el in at_stu.button if str(getattr(el, "key", "")).startswith("adapt_next_"))
        radio_el.set_value("A")
        next_btn.click()
        at_stu.run()
        assert not at_stu.exception

    done_md = html.unescape("\n".join(m.value for m in at_stu.markdown))
    assert "Adaptive Practice Summary" in done_md

    # Check Daily 5 renders cleanly without crashing
    at_stu.button("s_nav_daily5").click()
    at_stu.run()
    assert not at_stu.exception
    assert "Daily 5 Review" in "\n".join(m.value for m in at_stu.markdown)

    # 2. Faculty Portal -> Question Bank -> Bank Health & Self-Healing -> Draft & Approve Revision
    at_fac = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_fac.session_state["active_role"] = "faculty"
    at_fac.session_state["active_workspace"] = "Question Bank"
    at_fac.session_state["workspace"] = "Question Bank"
    at_fac.run()
    assert not at_fac.exception

    sub_ctrl = next(el for el in at_fac.segmented_control if getattr(el, "key", None) == "qbank_subtab")
    sub_ctrl.set_value("Bank Health & Self-Healing")
    at_fac.run()
    assert not at_fac.exception
    assert "Self-Healing Bank Guardrails" in html.unescape("\n".join(m.value for m in at_fac.markdown))

    # Draft proposal for target_q in UI & approve it cleanly
    gen_btn = at_fac.button(f"bh_gen_prop_{int(target_q['question_id'])}")
    gen_btn.click()
    at_fac.run()
    assert not at_fac.exception
    assert "Pending Repair Proposals" in "\n".join(m.value for m in at_fac.markdown)

    app_btn = next(el for el in at_fac.button if str(getattr(el, "key", "")).startswith("bh_app_"))
    app_btn.click()
    at_fac.run()
    assert not at_fac.exception
    assert "Self-Healing Action Completed" in html.unescape("\n".join(m.value for m in at_fac.markdown))

    # 3. Verify historical attempt STILL displays exact original stem & exact original answer key!
    hist_after = db.get_attempt_details(hist_aid)
    assert hist_after is not None
    orig_item_after = next(pq for pq in hist_after["per_question"] if int(pq["question_id"]) == int(target_q["question_id"]))
    assert orig_item_after["question_text"] == target_q["question_text"]
    assert orig_item_after["correct_option"] == t_corr
