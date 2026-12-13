"""Comprehensive tests for Feature 3: Hint Ladder, Anti-Leak Checks, Partial Credit, Timing & Signals."""

from __future__ import annotations

import html
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db
import scoring
from services.document_ingestion import ingest_course_material
from services.grounded_generator import generate_grounded_quiz_draft
from services.hint_service import (
    check_hint_safety,
    create_timer_state,
    finalize_timers_on_submit,
    focus_question_timer,
    generate_hint_for_rung,
    mask_decisive_terms_in_passage,
    pause_timer,
    resolve_question_grounding_chunks,
    snapshot_elapsed_times,
    verify_rung2_masked_passage,
)

_APP_PATH = str(PROJECT_ROOT / "app.py")


@pytest.fixture(autouse=True)
def isolated_hint_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "hint_ladder_test.db"
    monkeypatch.setenv("QUIZ_DB_PATH", str(db_file))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("AUDITOR_API_KEY", raising=False)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    return db_file


def _ingest_sample_notes() -> int:
    rep = ingest_course_material(
        filename="concurrency_and_memory.md",
        raw_bytes=(
            b"# Deadlock Preconditions\n"
            b"Four Coffman preconditions govern deadlocks: mutual exclusion, hold and wait, no preemption, and circular wait.\n\n"
            b"# Banker Safety Algorithm\n"
            b"Banker algorithm checks whether granting a resource request leaves every running process with a safe finish sequence.\n\n"
            b"# Translation Lookaside Buffer\n"
            b"A Translation Lookaside Buffer caches recent virtual-to-physical page translations inside fast associative hardware.\n"
        ),
        subject="Operating Systems",
    )
    assert rep.ingestion_status == "indexed"
    return rep.document_id


def _create_grounded_published_os_quiz(*, hints_enabled: bool = True, credit_preset: str = "standard") -> tuple[int, list[dict]]:
    doc_id = _ingest_sample_notes()
    out = generate_grounded_quiz_draft(
        subject="Operating Systems",
        topic="Deadlock Preconditions",
        difficulty="Medium",
        num_questions=5,
        document_ids=[doc_id],
        force_mock=True,
    )
    assert out.refused is False and out.draft_quiz_id is not None
    qid_quiz = int(out.draft_quiz_id)
    for item in out.generated_questions:
        db.approve_question(int(item["question_id"]), actor="faculty")
    db.save_quiz_settings(qid_quiz, hints_enabled=hints_enabled, credit_preset=credit_preset)
    db.publish_draft_quiz(qid_quiz, actor="faculty")
    loaded = db.get_quiz_with_questions(qid_quiz, published_only=True)
    assert loaded is not None
    return qid_quiz, list(loaded["questions"])


def test_hint_grounding_linked_retrieval_and_absent_evidence() -> None:
    # 1. Absent course materials -> all 3 rungs cleanly disabled (`unavailable`) with zero fabricated passage
    ungrounded_q = {
        "question_id": 999,
        "question_text": "What property characterizes quantum entanglement across Bell states?",
        "option_a": "Non-separable joint state correlation",
        "option_b": "Classical deterministic clock skew",
        "option_c": "Linear hash chaining overhead",
        "option_d": "Single-threaded cache warming",
        "correct_option": "A",
        "explanation": "Entangled Bell states cannot factorize into independent local states.",
    }
    for rung in (1, 2, 3):
        h = generate_hint_for_rung(
            ungrounded_q,
            rung=rung,
            subject="Quantum Physics",
            topic="Bell States",
            force_mock=True,
        )
        assert h.validation_status == "unavailable"
        assert h.source_chunk_ids == []
        assert "no supporting course note" in h.hint_text.lower()

    # 2. Linked question evidence -> Rung 1, 2, 3 all ground directly in linked chunk
    quiz_id, qs = _create_grounded_published_os_quiz()
    q0 = qs[0]
    chunks, used_linked = resolve_question_grounding_chunks(
        q0,
        subject="Operating Systems",
        topic="Deadlock Preconditions",
    )
    assert used_linked is True
    assert len(chunks) >= 1

    r1 = generate_hint_for_rung(q0, rung=1, subject="Operating Systems", topic="Deadlock Preconditions", force_mock=True)
    r2 = generate_hint_for_rung(q0, rung=2, subject="Operating Systems", topic="Deadlock Preconditions", prior_rungs=[r1], force_mock=True)
    r3 = generate_hint_for_rung(q0, rung=3, subject="Operating Systems", topic="Deadlock Preconditions", prior_rungs=[r1, r2], force_mock=True)
    assert r1.validation_status in ("valid", "replaced_safe_cue")
    assert r2.validation_status in ("valid", "replaced_safe_cue")
    assert r3.validation_status in ("valid", "replaced_safe_cue")
    assert r1.source_chunk_ids and r2.source_chunk_ids and r3.source_chunk_ids

    # 3. Unlinked manual question retrieves relevant Course Brain chunks automatically
    manual_id = db.save_quiz(
        {
            "subject": "Operating Systems",
            "topic": "Banker Safety Algorithm",
            "difficulty": "Medium",
            "questions": [
                {
                    "question_text": "What does the Banker algorithm verify before allocating resources?",
                    "option_a": "Whether a safe execution finish sequence remains for running processes",
                    "option_b": "Whether physical disk cylinders stay contiguous",
                    "option_c": "Whether mutex locks bypass kernel traps",
                    "option_d": "Whether TLB frames exceed RAM pages",
                    "correct_option": "A",
                    "explanation": "Banker checks safe finish sequences prior to granting dynamic requests.",
                },
                *[
                    {
                        "question_text": f"Auxiliary paging check {i} in Translation Lookaside Buffer lookups?",
                        "option_a": f"Caches recent virtual page mappings {i}",
                        "option_b": f"Flushes RAM on interrupt {i}",
                        "option_c": f"Halts scheduler preemption {i}",
                        "option_d": f"Encrypts kernel page zero {i}",
                        "correct_option": "A",
                        "explanation": f"TLB hardware caches recent page translations (item {i}).",
                    }
                    for i in range(2, 6)
                ],
            ],
        }
    )
    manual_q0 = db.get_quiz_with_questions(manual_id)["questions"][0]
    m_chunks, m_linked = resolve_question_grounding_chunks(
        manual_q0,
        subject="Operating Systems",
        topic="Banker Safety Algorithm",
    )
    assert m_linked is False
    assert len(m_chunks) >= 1
    mr2 = generate_hint_for_rung(manual_q0, rung=2, subject="Operating Systems", topic="Banker Safety Algorithm", force_mock=True)
    assert mr2.validation_status in ("valid", "replaced_safe_cue")
    assert "concurrency_and_memory.md" in mr2.source_filename


def test_term_masking_elimination_anti_leak_and_mocked_auditor_replacement() -> None:
    chunk_text = "A Translation Lookaside Buffer caches recent virtual-to-physical page translations inside fast associative hardware."
    question = {
        "question_id": 101,
        "question_text": "Which hardware cache speeds up virtual-to-physical page translation lookups?",
        "option_a": "Magnetic Tape Spooler",
        "option_b": "Translation Lookaside Buffer",
        "option_c": "Line Printer Queue",
        "option_d": "Floppy Sector Register",
        "correct_option": "B",
        "explanation": "Translation Lookaside Buffer caches recent page translations.",
    }
    valid_chunks = {
        7: {
            "chunk_id": 7,
            "content": chunk_text,
            "evidence_quote": chunk_text,
            "original_filename": "concurrency_and_memory.md",
            "source_locator": "Section: Translation Lookaside Buffer",
            "section_title": "Translation Lookaside Buffer",
        }
    }

    # 1. Rung 2 masks "Translation Lookaside Buffer" verbatim cleanly without destroying surrounding excerpt
    masked, count = mask_decisive_terms_in_passage(
        chunk_text,
        question_text=question["question_text"],
        correct_text=question["option_b"],
    )
    assert count >= 1 and "[_____]" in masked
    assert "translation lookaside buffer" not in masked.lower()
    ok_r2, err_r2 = verify_rung2_masked_passage(masked, chunk_text, chunk_text, question["option_b"])
    assert ok_r2 is True, err_r2

    # 2. Simulate Live LLM attempting to leak correct option in Rung 1, Rung 2 & Rung 3 -> BLOCKED & safely replaced!
    class LeakyHintCompletions:
        def create(self, **kwargs):
            user_txt = kwargs["messages"][1]["content"]
            rung_num = json.loads(user_txt)["rung"]
            if rung_num == 1:
                bad = {"hint_text": "Option B is right: remember Translation Lookaside Buffer!", "source_quote": "", "eliminated_options": []}
            elif rung_num == 2:
                bad = {"hint_text": f"Excerpt: {chunk_text}", "source_quote": chunk_text, "eliminated_options": []}
            else:
                bad = {"hint_text": "Eliminate C and D because B is the right answer!", "source_quote": "", "eliminated_options": ["B", "C"]}
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(bad)))])

    leaky_client = SimpleNamespace(chat=SimpleNamespace(completions=LeakyHintCompletions()))

    # Re-ingest notes so resolve_question_grounding_chunks finds chunk 1 cleanly
    _ingest_sample_notes()
    safe_r1 = generate_hint_for_rung(question, rung=1, subject="Operating Systems", topic="Memory", llm_client=leaky_client)
    assert safe_r1.validation_status == "replaced_safe_cue"
    assert "translation lookaside buffer" not in safe_r1.hint_text.lower()
    assert "option b" not in safe_r1.hint_text.lower()

    safe_r2 = generate_hint_for_rung(question, rung=2, subject="Operating Systems", topic="Memory", llm_client=leaky_client)
    assert safe_r2.validation_status == "replaced_safe_cue"
    assert "[_____]" in safe_r2.hint_text
    assert "translation lookaside buffer" not in safe_r2.hint_text.lower()

    safe_r3 = generate_hint_for_rung(question, rung=3, subject="Operating Systems", topic="Memory", llm_client=leaky_client)
    assert safe_r3.validation_status == "replaced_safe_cue"
    assert len(safe_r3.eliminated_options) == 2
    assert "B" not in safe_r3.eliminated_options
    assert "B" in safe_r3.remaining_options and len(safe_r3.remaining_options) == 2

    # 3. Mocked external hint auditor rejecting everything -> never shows unsafe hint, returns unavailable cleanly!
    always_reject_auditor = lambda hint, q: (False, "Mock auditor flagged hint")
    blocked = generate_hint_for_rung(
        question,
        rung=1,
        subject="Operating Systems",
        topic="Memory",
        force_mock=True,
        auditor_fn=always_reject_auditor,
    )
    assert blocked.validation_status == "unavailable"
    assert blocked.source_chunk_ids == []


def test_partial_credit_max_rung_presets_diagnostics_persistence_and_legacy_attempts() -> None:
    # 1. Schedule presets and max-rung-only rule
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=0, credit_preset="standard") == 1.00
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=1, credit_preset="standard") == 0.75
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=2, credit_preset="standard") == 0.50
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=3, credit_preset="standard") == 0.25
    assert scoring.compute_awarded_credit(is_correct=False, max_rung=0, credit_preset="standard") == 0.00
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=2, credit_preset="gentle") == 0.65
    assert scoring.compute_awarded_credit(is_correct=True, max_rung=2, credit_preset="strict") == 0.30

    quiz_id, qs = _create_grounded_published_os_quiz(hints_enabled=True, credit_preset="standard")

    # 2. Legacy/plain attempt without diagnostics still loads cleanly with raw score untouched
    plain_att = db.save_attempt(
        quiz_id,
        "Meera Nair",
        {int(q["question_id"]): q["correct_option"] for q in qs},
    )
    plain_details = db.get_attempt_details(plain_att)
    assert plain_details is not None
    assert plain_details["has_diagnostics"] is False
    assert plain_details["score"] == 5 and plain_details["percentage"] == 100.0

    # 3. Attempt with diagnostics: Q0 none+correct (1.0), Q1 r1+correct (0.75), Q2 r2+correct (0.50),
    #    Q3 r3+wrong (0.0), Q4 r3+correct (0.25) -> raw 4/5 (80.0%), hint-adjusted 2.50/5 (50.0%)!
    wrong_for_q3 = next(c for c in ("A", "B", "C", "D") if c != qs[3]["correct_option"])
    ans_map = {
        int(qs[0]["question_id"]): qs[0]["correct_option"],
        int(qs[1]["question_id"]): qs[1]["correct_option"],
        int(qs[2]["question_id"]): qs[2]["correct_option"],
        int(qs[3]["question_id"]): wrong_for_q3,
        int(qs[4]["question_id"]): qs[4]["correct_option"],
    }
    diag_in = {
        int(qs[0]["question_id"]): {"confidence": None, "time_seconds": 9.5, "hint_level": 0},
        int(qs[1]["question_id"]): {"confidence": "sure", "time_seconds": 14.0, "hint_level": 1},
        int(qs[2]["question_id"]): {"confidence": "certain", "time_seconds": 21.5, "hint_level": 2, "evidence_quote": "Banker safety check", "evidence_locator": "Sec 2"},
        int(qs[3]["question_id"]): {"confidence": "guess", "time_seconds": 18.0, "hint_level": 3},
        int(qs[4]["question_id"]): {"confidence": None, "time_seconds": 11.0, "hint_level": 3},
    }
    diag_att = db.save_attempt(quiz_id, "Aarav Sharma", ans_map, diagnostics=diag_in)
    det = db.get_attempt_details(diag_att)
    assert det is not None
    assert det["has_diagnostics"] is True
    assert det["score"] == 4 and det["percentage"] == 80.0  # Raw untouched!
    assert det["hint_adjusted_score"] == 2.50
    assert det["hint_adjusted_percentage"] == 50.0
    assert det["rungs_breakdown"] == {0: 1, 1: 1, 2: 1, 3: 2}
    assert det["per_question"][0]["confidence"] is None
    assert det["per_question"][1]["awarded_credit"] == 0.75
    assert det["per_question"][3]["awarded_credit"] == 0.00  # Wrong -> zero credit
    assert det["per_question"][4]["awarded_credit"] == 0.25

    # Cohort aggregate hint analytics reflects diagnostic responses cleanly
    agg = db.get_faculty_hint_analytics(quiz_id=quiz_id)
    assert agg["total_responses"] == 5
    assert agg["hints_opened_responses"] == 4


def test_session_timer_abstraction_pauses_cleanly_and_survives_reruns() -> None:
    fake_now = [100.0]
    clk = lambda: fake_now[0]
    t = create_timer_state()

    # Enter Q1 at t=100, rerun on Q1 at t=107 (continuous timing, no reset/loss)
    focus_question_timer(t, 1, clock=clk)
    fake_now[0] = 107.0
    focus_question_timer(t, 1, clock=clk)
    fake_now[0] = 112.0
    assert snapshot_elapsed_times(t, clock=clk)[1] == 12.0

    # Switch to Q2 at t=112
    focus_question_timer(t, 2, clock=clk)
    fake_now[0] = 122.0
    pause_timer(t, clock=clk)

    # Away in another tab/workspace for 180 seconds -> PAUSED, must not accumulate!
    fake_now[0] = 302.0
    assert snapshot_elapsed_times(t, clock=clk)[2] == 10.0

    # Resume Q2 for 5 seconds then finalize
    focus_question_timer(t, 2, clock=clk)
    fake_now[0] = 307.0
    final = finalize_timers_on_submit(t, [1, 2, 3], clock=clk)
    assert final == {1: 12.0, 2: 15.0, 3: 0.0}


def test_student_runner_full_hint_ladder_no_hint_r1_r2_r3_and_isolation_apptest() -> None:
    quiz_id, qs = _create_grounded_published_os_quiz(hints_enabled=True, credit_preset="standard")

    # Disabled-hint quiz created alongside to verify Faculty enable/disable + isolation
    disabled_id, _ = _create_grounded_published_os_quiz(hints_enabled=False, credit_preset="standard")

    fake_now = [10.0]
    at = AppTest.from_file(_APP_PATH, default_timeout=25)
    at.session_state["_hint_clock"] = lambda: fake_now[0]
    at.session_state["active_role"] = "student"
    at.session_state["current_student"] = "Aarav Sharma"
    at.session_state["active_workspace"] = "My Assessments"
    at.session_state["workspace"] = "My Assessments"
    at.session_state["student_active_quiz_id"] = quiz_id
    at.session_state["student_stage"] = "instructions"
    at.run()
    assert not at.exception

    # Instructions show partial credit policy & hide answers cleanly
    inst_md = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Hint Ladder Enabled" in inst_md
    assert "Faculty Rationale" not in inst_md

    # Start Assessment
    at.button("instructions_start_btn").click()
    at.run()
    assert not at.exception

    # Ensure no answer spoilers appear during taking
    taking_md = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Faculty Rationale" not in taking_md

    # Q0 (idx 0): NO HINT, confidence left optional/unselected, answer correctly
    qid0 = int(qs[0]["question_id"])
    at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid0}").set_value(qs[0]["correct_option"])
    at.run()
    assert not at.exception

    # Q1 (idx 1): Next -> open Hint Ladder -> Rung 1 -> answer correctly
    fake_now[0] = 22.0
    at.button("arena_next_btn").click()
    at.run()
    qid1 = int(qs[1]["question_id"])
    at.button(f"arena_hint_tog_aarav-sharma_{quiz_id}_{qid1}").click()
    at.run()
    at.button(f"arena_hint_r1_aarav-sharma_{quiz_id}_{qid1}").click()
    at.run()
    assert not at.exception
    md_r1 = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Rung 1 · Concept Nudge" in md_r1
    assert "correct answer is" not in md_r1.lower()
    at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid1}").set_value(qs[1]["correct_option"])
    at.run()

    # Q2 (idx 2): Next -> open Hint -> Rung 1 THEN Rung 2 (max rung only!) -> answer correctly
    fake_now[0] = 35.0
    at.button("arena_next_btn").click()
    at.run()
    qid2 = int(qs[2]["question_id"])
    at.button(f"arena_hint_tog_aarav-sharma_{quiz_id}_{qid2}").click()
    at.run()
    at.button(f"arena_hint_r1_aarav-sharma_{quiz_id}_{qid2}").click()
    at.run()
    at.button(f"arena_hint_r2_aarav-sharma_{quiz_id}_{qid2}").click()
    at.run()
    md_r2 = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Rung 2 · Source Passage" in md_r2
    assert "[_____]" in md_r2
    at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid2}").set_value(qs[2]["correct_option"])
    at.run()

    # Q3 (idx 3): Next -> open Rung 3 -> check elimination without revealing correct answer -> answer correctly
    fake_now[0] = 50.0
    at.button("arena_next_btn").click()
    at.run()
    qid3 = int(qs[3]["question_id"])
    at.button(f"arena_hint_tog_aarav-sharma_{quiz_id}_{qid3}").click()
    at.run()
    at.button(f"arena_hint_r3_aarav-sharma_{quiz_id}_{qid3}").click()
    at.run()
    md_r3 = html.unescape("\n".join(m.value for m in at.markdown))
    assert "Rung 3 · Elimination Help" in md_r3
    assert "Ruled Out:" in md_r3
    at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid3}").set_value(qs[3]["correct_option"])
    at.run()

    # Q4 (idx 4): Next -> leave UNANSWERED, toggle Exam Sheet Mode & confirm prior selections survived
    fake_now[0] = 65.0
    at.button("arena_next_btn").click()
    at.run()
    v_ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "arena_view_mode")
    v_ctrl.set_value("Exam Sheet")
    at.run()
    assert not at.exception
    assert at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid0}").value == qs[0]["correct_option"]
    assert at.radio(f"arena_radio_aarav-sharma_{quiz_id}_{qid3}").value == qs[3]["correct_option"]

    # Check Student B isolation while Quiz 1 in progress -> Meera Nair has 0/5 answered & paused Aarav timer!
    at.selectbox("student_profile_select").set_value("Meera Nair")
    at.run()
    assert at.session_state["student_answers"].get("Meera Nair", {}) == {}
    # Switch back to Aarav Sharma cleanly & navigate to disabled-hint quiz -> confirm zero hint button renders
    at.selectbox("student_profile_select").set_value("Aarav Sharma")
    at.run()
    at.session_state["student_active_quiz_id"] = disabled_id
    at.session_state["student_stage"] = "taking"
    at.run()
    assert not any(
        str(getattr(b, "key", "")).startswith(f"arena_hint_tog_aarav-sharma_{disabled_id}_")
        for b in at.button
    )

    # Return to main quiz & submit cleanly (4 answered, 1 blank -> confirm prompt -> Submit anyway)
    fake_now[0] = 80.0
    at.session_state["student_active_quiz_id"] = quiz_id
    at.session_state["student_stage"] = "taking"
    at.run()
    at.button("arena_submit_btn").click()
    at.run()
    at.button("arena_confirm_submit_btn").click()
    at.run()
    assert not at.exception

    # Results check: Raw Score 4/5 (80.0%) vs Hint-Adjusted 2.50/5 (50.0%): 1.00 + 0.75 + 0.50 + 0.25 + 0.00!
    res_md = html.unescape("\n".join(m.value for m in at.markdown))
    assert "4 / 5 correct · Raw Score (80.0%)" in res_md
    assert "2.50/5" in res_md or "2.50 / 5" in res_md
    assert "Formative Learning Signals" in res_md
    assert "Hint: Rung 1" in res_md and "Hint: Rung 2" in res_md and "Hint: Rung 3" in res_md

    att_id = int(at.session_state["arena_submitted_attempt_id"])
    det = db.get_attempt_details(att_id)
    assert det is not None and det["has_diagnostics"] is True
    assert det["score"] == 4 and det["hint_adjusted_score"] == 2.50
    assert det["per_question"][0]["time_seconds"] >= 12.0
    assert det["per_question"][1]["hint_level"] == 1
    assert det["per_question"][2]["hint_level"] == 2  # Max rung only (R1 + R2 -> R2!)
    assert det["per_question"][3]["hint_level"] == 3
    assert det["per_question"][4]["awarded_credit"] == 0.0

    # Verify Faculty Portal renders cohort aggregates while hiding individual student focus/confidence signals
    at_fac = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_fac.session_state["active_role"] = "faculty"
    at_fac.session_state["active_workspace"] = "Results & Analytics"
    at_fac.session_state["workspace"] = "Results & Analytics"
    at_fac.run()
    assert not at_fac.exception
    fac_md = html.unescape("\n".join(m.value for m in at_fac.markdown))
    assert "Cohort Hint Ladder Usage (Aggregate Only)" in fac_md
    assert "Focus Time:" not in fac_md
    assert "Confidence:" not in fac_md
