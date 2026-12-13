"""Tests for Feature 4: Misconception DNA (schemas, verification, classifier, RAG autopsy, Radar, Reteach & Seed)."""

from __future__ import annotations

import html
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pydantic import ValidationError
import pytest
from streamlit.testing.v1 import AppTest

import db
import schemas
import scoring
from seed_db import FICTIONAL_SEED_STUDENTS, seed_database
from services.document_ingestion import ingest_course_material
from services.misconception_service import (
    build_faculty_insight_report_markdown,
    build_reteach_quiz_draft,
    build_student_study_report_markdown,
    explain_mistake_with_rag,
    propose_distractor_misconceptions_for_question,
    verify_distractor_misconception,
)

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _sample_os_question() -> dict[str, Any]:
    return {
        "question_text": "Which statement accurately describes threads inside the same operating system process?",
        "option_a": "Threads within the same process share a heap and global address space.",
        "option_b": "Threads maintain completely separate virtual address spaces from each other.",
        "option_c": "Threads always require full page-table replacement on every switch.",
        "option_d": "Threads cannot share open file descriptors.",
        "correct_option": "A",
        "explanation": "Threads belonging to the same process share code, heap, and file descriptors while keeping private stacks/registers.",
    }


def test_misconception_schemas_and_unclassified_verifier_guard() -> None:
    # Cannot attach classified misconception without student-friendly description & correction
    with pytest.raises(ValidationError):
        schemas.DistractorMisconceptionItem(
            option_key="b",
            misconception_label="confusing process and thread",
            description="Too short",
            corrective_explanation="Also tiny",
        )

    # Normalizes option letter cleanly & rejects labeling the correct option
    q = _sample_os_question()
    ok_valid, norm_lbl, _ = verify_distractor_misconception(
        q,
        "B",
        "confusing process and thread",
        "Students assume threads isolate virtual memory just like independent processes.",
        "Threads inside one process share the heap and virtual address space unlike separate processes.",
    )
    assert ok_valid is True
    assert norm_lbl == "confusing process and thread"

    # Reject domain-mismatched claim -> degrades to unclassified
    ok_mismatch, lbl_mismatch, _ = verify_distractor_misconception(
        q,
        "B",
        "confusing primary key and foreign key",
        "Students confuse SQL relational joins with foreign key uniqueness constraints.",
        "Primary keys uniquely identify rows in a table while foreign keys link tables.",
    )
    assert ok_mismatch is False
    assert lbl_mismatch == "unclassified"

    # Generic filler distractor -> never fabricates a verified label
    filler_q = {
        "question_text": "What happens during deadlock prevention in operating systems?",
        "option_a": "Hold and wait condition is disallowed upfront.",
        "option_b": "Alternative non-supported claim (1.1) regarding Deadlocks",
        "option_c": "Contrived dummy choice without concept grounding",
        "option_d": "Circular wait cycles remain possible indefinitely",
        "correct_option": "A",
        "explanation": "Deadlock prevention breaks at least one Coffman condition before execution begins.",
    }
    rows = propose_distractor_misconceptions_for_question(
        filler_q,
        subject="Operating Systems",
        topic="Deadlocks",
        use_live=False,
    )
    by_opt = {r["option_key"]: r for r in rows}
    assert "A" not in by_opt
    assert by_opt["B"]["misconception_label"] == "unclassified"
    assert by_opt["B"]["verified"] is False


def test_all_five_diagnostic_categories_and_missing_signal_fallback() -> None:
    # 1. careless_slip: wrong + guess + unusually short vs own baseline (>= 3 timed records)
    assert (
        scoring.classify_answer_signal(
            is_correct=False,
            is_unanswered=False,
            confidence="guess",
            time_seconds=2.5,
            verified_misconception_label="confusing process and thread",
            student_median_time=20.0,
            student_timed_count=4,
        )
        == "careless_slip"
    )
    # 2. likely_misconception: wrong + high confidence (sure/certain) + verified misconception
    assert (
        scoring.classify_answer_signal(
            is_correct=False,
            is_unanswered=False,
            confidence="certain",
            time_seconds=18.0,
            verified_misconception_label="confusing process and thread",
            student_median_time=20.0,
            student_timed_count=4,
        )
        == "likely_misconception"
    )
    # 3. knowledge_gap: wrong + guess (normal time / no fast slip) + NO verified misconception
    assert (
        scoring.classify_answer_signal(
            is_correct=False,
            is_unanswered=False,
            confidence="guess",
            time_seconds=16.0,
            verified_misconception_label=None,
            student_median_time=20.0,
            student_timed_count=4,
        )
        == "knowledge_gap"
    )
    # 4. possible_lucky_guess: correct + guess
    assert (
        scoring.classify_answer_signal(
            is_correct=True,
            is_unanswered=False,
            confidence="guess",
            time_seconds=14.0,
        )
        == "possible_lucky_guess"
    )
    # 5. understood: correct + sure/certain
    assert (
        scoring.classify_answer_signal(
            is_correct=True,
            is_unanswered=False,
            confidence="sure",
            time_seconds=14.0,
        )
        == "understood"
    )
    # Fallback when confidence & time are missing -> conservative unclassified
    assert (
        scoring.classify_answer_signal(
            is_correct=False,
            is_unanswered=False,
            confidence=None,
            time_seconds=None,
            verified_misconception_label="confusing process and thread",
        )
        == "unclassified"
    )
    assert (
        scoring.classify_answer_signal(
            is_correct=True,
            is_unanswered=False,
            confidence=None,
            time_seconds=None,
        )
        == "unclassified"
    )


def test_contrasting_student_profiles_isolation_and_radar_thresholds() -> None:
    db.init_course_brain_db()
    req = schemas.QuizRequest(
        subject="Operating Systems",
        topic="Processes and Threads",
        difficulty="Easy",
        num_questions=5,
    )
    from mock_bank import generate_mock_quiz

    payload, _ = generate_mock_quiz(req, seed=107)
    intel = [
        {
            "concept": "Processes and Threads",
            "distractor_misconceptions": propose_distractor_misconceptions_for_question(
                q.model_dump(),
                subject="Operating Systems",
                topic="Processes and Threads",
                use_live=False,
            ),
        }
        for q in payload.questions
    ]
    quiz_id = db.save_quiz(payload, meta={"mode": "MOCK_MODE"}, intelligence_items=intel)
    quiz = db.get_quiz_with_questions(quiz_id)
    assert quiz is not None
    qs = quiz["questions"]

    # Profile A ("Rohan Verma"): picks wrong distractors with high confidence -> likely_misconception
    ans_rohan = {
        int(qs[0]["question_id"]): next(opt for opt in ("A", "B", "C", "D") if opt != qs[0]["correct_option"]),
        int(qs[1]["question_id"]): next(opt for opt in ("A", "B", "C", "D") if opt != qs[1]["correct_option"]),
        int(qs[2]["question_id"]): qs[2]["correct_option"],
        int(qs[3]["question_id"]): qs[3]["correct_option"],
        int(qs[4]["question_id"]): qs[4]["correct_option"],
    }
    diag_rohan = {
        int(q["question_id"]): {"confidence": "certain", "time_seconds": 19.0, "hint_level": 0}
        for q in qs
    }
    rohan_aid = db.save_attempt(quiz_id, "Rohan Verma", ans_rohan, diagnostics=diag_rohan, attempt_origin="live_demo")

    # Profile B ("Aarav Sharma"): right answer with Guess -> possible_lucky_guess
    ans_aarav = {int(q["question_id"]): q["correct_option"] for q in qs}
    diag_aarav = {
        int(q["question_id"]): {"confidence": "guess" if idx == 0 else "certain", "time_seconds": 14.0, "hint_level": 0}
        for idx, q in enumerate(qs)
    }
    aarav_aid = db.save_attempt(quiz_id, "Aarav Sharma", ans_aarav, diagnostics=diag_aarav, attempt_origin="live_demo")

    rohan_details = db.get_attempt_details(rohan_aid)
    aarav_details = db.get_attempt_details(aarav_aid)
    assert rohan_details is not None and aarav_details is not None
    assert rohan_details["per_question"][0]["error_class"] == "likely_misconception"
    assert aarav_details["per_question"][0]["error_class"] == "possible_lucky_guess"
    assert aarav_details["per_question"][1]["error_class"] == "understood"

    # Radar min_sample threshold check: 2 < 5 -> percentages & trends withheld
    radar_small = db.get_misconception_radar_data(min_sample=5)
    assert radar_small["cohort_attempts"] == 2
    assert radar_small["live_attempts"] == 2
    assert radar_small["seeded_attempts"] == 0
    assert radar_small["meets_sample_threshold"] is False
    if radar_small["misconception_patterns"]:
        assert radar_small["misconception_patterns"][0]["attempts_affected_pct"] is None

    # Student isolation: Aarav's Study Report never includes Rohan's missed misconceptions or name
    study_aarav = db.get_student_study_snapshot("Aarav Sharma")
    study_rohan = db.get_student_study_snapshot("Rohan Verma")
    assert study_aarav["repeated_misconceptions"] == []
    assert len(study_rohan["repeated_misconceptions"]) >= 1
    aarav_md = build_student_study_report_markdown(study_aarav)
    assert "Aarav Sharma" in aarav_md
    assert "Rohan Verma" not in aarav_md


def test_explain_mistake_rag_grounded_refusal_and_privacy() -> None:
    db.init_course_brain_db()
    q = _sample_os_question()
    q_wrong = {
        "question_id": 42,
        **q,
        "selected_option": "B",
        "is_correct": False,
        "misconception_description": "Threads share heap unlike separate processes.",
        "misconception_correction": "Only processes keep isolated page tables and heaps.",
    }

    # 1. Empty Course Brain -> explicit honest refusal, zero invented citations
    refused = explain_mistake_with_rag(
        q_wrong,
        subject="Operating Systems",
        topic="Processes",
        force_mock=True,
    )
    assert refused.status == "insufficient_evidence"
    assert refused.citations == []

    # 2. Index OS notes -> grounded citation & zero student PII in live LLM prompt
    note_bytes = (
        "# Process vs Thread Isolation\n\n"
        "Operating system threads executing inside the same process share the same heap memory, "
        "global variables, and open file descriptors, while each thread keeps its own register state and call stack.\n"
        "In contrast, independent processes hold separate virtual address spaces and isolated heaps."
    ).encode("utf-8")
    ing = ingest_course_material(
        filename="os_threads.md",
        raw_bytes=note_bytes,
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    assert ing.ingestion_status == "indexed"

    grounded_offline = explain_mistake_with_rag(
        q_wrong,
        subject="Operating Systems",
        topic="Threads",
        force_mock=True,
    )
    assert grounded_offline.status == "grounded"
    assert len(grounded_offline.citations) >= 1
    assert grounded_offline.citations[0]["original_filename"] == "os_threads.md"

    captured_prompts: list[str] = []

    class _FakeCompletions:
        def create(self, **kwargs):
            captured_prompts.append(str(kwargs.get("messages")))
            msg = SimpleNamespace(content="Threads share the heap within one process while processes keep isolated memory.")
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=None)

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    grounded_live = explain_mistake_with_rag(
        q_wrong,
        subject="Operating Systems",
        topic="Threads",
        force_mock=False,
        llm_client=fake_client,
    )
    assert grounded_live.status == "grounded"
    assert len(captured_prompts) == 1
    # Ensure no student names leak into RAG prompt
    assert "Rohan" not in captured_prompts[0]
    assert "Aarav" not in captured_prompts[0]


def test_seed_30_students_reset_safety_radar_insight_and_reteach_draft() -> None:
    # --reset without explicit confirmation must refuse safely
    with pytest.raises(ValueError, match="confirmation"):
        seed_database(reset=True, confirm_reset=False)

    counts = seed_database(reset=False)
    assert counts["attempts"] == 35
    all_attempts = db.get_all_attempts()
    assert {a["student_name"] for a in all_attempts} == set(FICTIONAL_SEED_STUDENTS)
    assert len(FICTIONAL_SEED_STUDENTS) == 30

    # Add a live attempt, re-run seed_database(reset=False), confirm live attempt is preserved
    quiz1 = db.get_quiz_with_questions(1)
    assert quiz1 is not None
    live_aid = db.save_attempt(
        1,
        "Live Student Demo",
        {int(q["question_id"]): q["correct_option"] for q in quiz1["questions"]},
        diagnostics={
            int(q["question_id"]): {"confidence": "certain", "time_seconds": 12.0, "hint_level": 0}
            for q in quiz1["questions"]
        },
        attempt_origin="live_demo",
    )
    counts_after = seed_database(reset=False)
    assert counts_after["attempts"] == 36
    all_after = db.get_all_attempts()
    assert any(int(a["attempt_id"]) == live_aid and a["attempt_origin"] == "live_demo" for a in all_after)

    # Radar threshold passes (>= 5) and renders patterns + insight Markdown cleanly
    radar = db.get_misconception_radar_data(min_sample=5)
    assert radar["meets_sample_threshold"] is True
    assert radar["seeded_attempts"] == 35
    assert radar["live_attempts"] == 1
    assert len(radar["misconception_patterns"]) >= 1

    insight = db.get_faculty_insight_snapshot()
    insight_md = build_faculty_insight_report_markdown(insight)
    assert "Hardest Concepts" in insight_md
    assert "Dominant Verified Misconception Patterns" in insight_md
    assert "Items Needing Faculty Review" in insight_md

    # Build Reteach Quiz: reuses approved bank questions first, never auto-publishes!
    reteach = build_reteach_quiz_draft(
        subject="Operating Systems",
        target_topic="Deadlocks and Threads",
        target_misconceptions=["confusing process and thread"],
        difficulty="Medium",
        num_questions=5,
        force_mock=True,
    )
    assert reteach["workflow_status"] == "draft"
    assert reteach["bank_reused_count"] >= 1
    draft_quiz = db.get_quiz_with_questions(int(reteach["draft_quiz_id"]), published_only=False)
    assert draft_quiz is not None
    assert draft_quiz["workflow_status"] == "draft"
    assert str(draft_quiz["quiz_code"]).startswith("DRAFT-")


def test_app_ui_radar_and_student_study_report_and_autopsy() -> None:
    seed_database(reset=False)

    # Faculty opens Misconception Radar -> sees threshold met, Insight download & Reteach Draft CTA
    at_fac = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_fac.session_state["active_role"] = "faculty"
    at_fac.session_state["active_workspace"] = "Misconception Radar"
    at_fac.session_state["workspace"] = "Misconception Radar"
    at_fac.run()
    assert not at_fac.exception
    fac_md = html.unescape("\n".join(m.value for m in at_fac.markdown))
    assert "Misconception Radar" in fac_md
    assert "Ranked Distractor Misconception Patterns" in fac_md
    assert len(at_fac.get("download_button")) == 1

    # Clicking Create Reteach Quiz Draft -> saves draft and switches cleanly into Receipts & Quality Gate
    at_fac.button("radar_create_reteach_btn").click()
    at_fac.run()
    assert not at_fac.exception
    assert at_fac.session_state["active_workspace"] == "Create Quiz"
    assert at_fac.session_state["create_studio_subtab"] == "Receipts & Quality Gate"

    # Student Rohan Verma -> My Results sees Mistake Autopsy & My Progress sees Study Report
    at_stu = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_stu.session_state["active_role"] = "student"
    at_stu.session_state["current_student"] = "Rohan Verma"
    at_stu.session_state["active_workspace"] = "My Results"
    at_stu.session_state["workspace"] = "My Results"
    at_stu.run()
    assert not at_stu.exception
    stu_res_md = html.unescape("\n".join(m.value for m in at_stu.markdown))
    assert "Personal Mistake Autopsy" in stu_res_md

    # Trigger Explain my mistake button cleanly (without Course Brain notes -> honest refusal)
    explain_btns = [b for b in at_stu.button if getattr(b, "key", "").startswith("student_results_review_filter_explain_btn_")]
    assert len(explain_btns) >= 1
    explain_btns[0].click()
    at_stu.run()
    assert not at_stu.exception
    explained_md = html.unescape("\n".join(m.value for m in at_stu.markdown))
    assert "Insufficient Course Notes" in explained_md or "Grounded RAG Explanation" in explained_md

    # Switch to My Progress -> Study Report renders + Markdown export exists
    at_stu.button("s_nav_progress").click()
    at_stu.run()
    assert not at_stu.exception
    prog_md = html.unescape("\n".join(m.value for m in at_stu.markdown))
    prog_caps = "\n".join(c.value for c in at_stu.caption)
    assert "Personal Study Report (Grounded Guidance)" in prog_md
    assert "Sample size:" in prog_caps
    assert len(at_stu.get("download_button")) >= 1

    # Verify Receipts queue & Database Lab previews expose new supplementary tables cleanly
    draft_id = int(at_fac.session_state["radar_last_reteach_draft_id"])
    draft_details = db.get_quiz_with_questions(draft_id, published_only=False)
    assert draft_details is not None and draft_details["questions"]
    target_qid = int(draft_details["questions"][0]["question_id"])
    target_corr = str(draft_details["questions"][0]["correct_option"]).upper()
    wrong_opt = next(o for o in ("A", "B", "C", "D") if o != target_corr)
    db.save_question_misconceptions(
        target_qid,
        [
            {
                "option_key": wrong_opt,
                "misconception_label": "faculty edited boundary confusion",
                "description": "Students mix inclusive vs exclusive slice endpoints here.",
                "corrective_explanation": "Python slice stops before the upper bound index.",
                "verified": True,
                "source": "faculty",
            }
        ],
    )
    saved_miscs = db.get_question_misconceptions(target_qid, verified_only=True)
    assert any(m["misconception_label"] == "faculty edited boundary confusion" for m in saved_miscs)
    assert len(db.get_table_preview("question_misconceptions", limit=10)) >= 1
    assert len(db.get_table_preview("attempt_origin", limit=10)) >= 1
