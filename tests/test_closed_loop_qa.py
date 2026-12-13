"""End-to-end closed-loop QA integration, migration idempotence, security, and failure-state tests."""

from __future__ import annotations

import html
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

import config
import db
import llm_service
from schemas import QuizRequest
import scoring
from services.adaptive_service import (
    answer_daily5_review_item,
    build_concept_mastery_path,
    select_next_adaptive_question,
    update_concept_mastery_estimate,
)
from services.document_ingestion import ingest_course_material
from services.evidence_service import verify_quote_against_chunk
from services.grounded_generator import generate_grounded_quiz_draft
from services.hint_service import generate_hint_for_rung
from services.item_health_service import (
    approve_repair_proposal,
    generate_repair_proposal,
    recompute_all_item_stats,
)
from services.knowledge_galaxy import build_knowledge_galaxy, fill_syllabus_gap
from services.misconception_service import (
    build_reteach_quiz_draft,
    explain_mistake_with_rag,
)
from services.question_bank_import import import_question_bank_file
from services.retrieval_service import retrieve_chunks

_APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


def _make_sample_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "Operating Systems Lecture 8: Deadlocks & Synchronization\n\n"
        "Four Coffman conditions must hold simultaneously for a deadlock to occur:\n"
        "1. Mutual exclusion: At least one resource must be held in a non-sharable mode.\n"
        "2. Hold and wait: A process holding at least one resource waits for additional resources.\n"
        "3. No preemption: Resources are released only voluntarily after task completion.\n"
        "4. Circular wait: A closed chain of processes waits cyclically on held resources.\n\n"
        "Banker safety algorithm verifies safe execution sequences before granting dynamic requests.",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        "Operating Systems Lecture 9: Virtual Memory & Paging\n\n"
        "Translation Lookaside Buffer (TLB) caches recent page-to-frame address mappings in associative hardware.\n"
        "Thrashing happens when excessive page faults dominate useful CPU execution time.",
    )
    return doc.tobytes()


def test_migration_idempotence_on_preexisting_non_empty_5table_db(tmp_path: Path) -> None:
    """Legacy populated 5-table DB migrates idempotently without losing data or altering core columns."""
    legacy_db = tmp_path / "legacy_5table.db"
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(
            """
            CREATE TABLE quizzes (
                quiz_id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy', 'Medium')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE questions (
                question_id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
                question_text TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL,
                correct_option TEXT NOT NULL CHECK(correct_option IN ('A', 'B', 'C', 'D')),
                explanation TEXT NOT NULL
            );
            CREATE TABLE attempts (
                attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
                student_name TEXT NOT NULL,
                score INTEGER NOT NULL,
                total_questions INTEGER NOT NULL,
                unanswered INTEGER NOT NULL DEFAULT 0,
                percentage REAL NOT NULL,
                attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE attempt_answers (
                attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
                question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
                selected_option TEXT NULL CHECK(selected_option IN ('A', 'B', 'C', 'D')),
                is_correct INTEGER NOT NULL CHECK(is_correct IN (0, 1)),
                PRIMARY KEY (attempt_id, question_id)
            );
            CREATE TABLE generation_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
                mode TEXT NOT NULL,
                model_used TEXT,
                validation_status TEXT,
                latency_ms INTEGER,
                raw_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.execute("INSERT INTO quizzes (subject, topic, difficulty) VALUES ('Python Basics', 'Lists', 'Easy')")
        for i in range(1, 6):
            conn.execute(
                """
                INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation)
                VALUES (1, ?, 'Alpha', 'Beta', 'Gamma', 'Delta', 'A', 'Alpha correctly explains this legacy item.')
                """,
                (f"Legacy question {i} preserved safely across schema migrations?",),
            )
        conn.execute(
            "INSERT INTO attempts (quiz_id, student_name, score, total_questions, unanswered, percentage) VALUES (1, 'Aarav Sharma', 5, 5, 0, 100.0)"
        )
        for qid in range(1, 6):
            conn.execute(
                "INSERT INTO attempt_answers (attempt_id, question_id, selected_option, is_correct) VALUES (1, ?, 'A', 1)",
                (qid,),
            )
        conn.execute(
            "INSERT INTO generation_logs (quiz_id, mode, model_used, validation_status, latency_ms, raw_json) VALUES (1, 'MOCK_MODE', 'legacy', 'VALID', 10, '{}')"
        )
        conn.commit()
    finally:
        conn.close()

    # Run supplementary & core migrations repeatedly
    db.init_course_brain_db(legacy_db)
    db.init_db(legacy_db)
    db.init_course_brain_db(legacy_db)

    assert db.table_counts(legacy_db) == {
        "quizzes": 1,
        "questions": 5,
        "attempts": 1,
        "attempt_answers": 5,
        "generation_logs": 1,
    }
    with db.get_conn(legacy_db) as check_conn:
        assert [r["name"] for r in check_conn.execute("PRAGMA table_info(quizzes)").fetchall()] == [
            "quiz_id",
            "subject",
            "topic",
            "difficulty",
            "created_at",
        ]
        assert [r["name"] for r in check_conn.execute("PRAGMA table_info(questions)").fetchall()] == [
            "question_id",
            "quiz_id",
            "question_text",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
            "explanation",
        ]
    details = db.get_attempt_details(1, db_path=legacy_db)
    assert details is not None
    assert details["score"] == 5
    assert len(details["per_question"]) == 5


def test_corrupted_uploads_and_xss_filename_safety() -> None:
    """Corrupted binary files & script-tag filenames fail cleanly without raw crashes or HTML injection."""
    for ext in ("pdf", "docx", "pptx", "xlsx"):
        rep = ingest_course_material(
            filename=f"<script>alert(1)</script>corrupt.{ext}",
            raw_bytes=b"NOT_A_VALID_ARCHIVE_OR_PDF_PAYLOAD_000111",
            subject="Operating Systems",
            force_offline_embeddings=True,
        )
        assert rep.ingestion_status == "failed"
        assert rep.chunk_count == 0
        assert rep.errors

    # Corrupted XLSX & malformed JSON in Question Bank Import raise friendly ValueError/JSONDecodeError
    with pytest.raises(ValueError, match="Could not read XLSX"):
        import_question_bank_file(filename="broken.xlsx", raw_bytes=b"not a zip xlsx")
    with pytest.raises(json.JSONDecodeError):
        import_question_bank_file(filename="broken.json", raw_bytes=b"{invalid json")

    # Malicious filename renders strictly HTML-escaped in Course Brain UI
    xss_rep = ingest_course_material(
        filename="<img src=x onerror=alert(99)>.txt",
        raw_bytes=b"Mutual exclusion means at least one resource is held in non-sharable mode safely.",
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    assert xss_rep.ingestion_status == "indexed"

    at = AppTest.from_file(_APP_PATH, default_timeout=25)
    at.session_state["active_role"] = "faculty"
    at.session_state["active_workspace"] = "Course Brain"
    at.session_state["workspace"] = "Course Brain"
    at.run()
    assert not at.exception
    joined_html = "\n".join(m.value for m in at.markdown)
    # In Markdown text `**<img ...>**`, React/marked neutralizes tags, and inside code backticks/alerts:
    assert "<code>" in joined_html or "`<img src=x onerror=alert(99)>.txt`" in joined_html
    assert not any("<img src=x" in m.value and "<div" in m.value for m in at.markdown)


def test_detach_rejected_and_publish_only_approved_questions() -> None:
    """Publishing excludes explicitly rejected candidates cleanly when >=5 approved questions exist."""
    ingest_course_material(
        filename="deadlocks_lecture.pdf",
        raw_bytes=_make_sample_pdf_bytes(),
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    outcome = generate_grounded_quiz_draft(
        subject="Operating Systems",
        topic="Deadlocks & Synchronization",
        difficulty="Medium",
        num_questions=6,
        force_mock=True,
    )
    assert outcome.draft_quiz_id is not None
    did = int(outcome.draft_quiz_id)
    qids = [int(q["question_id"]) for q in outcome.generated_questions]

    # Reject Q1, approve remaining 5 questions
    db.reject_question(qids[0], reason="Ambiguous wording", actor="faculty")
    for qid in qids[1:]:
        db.approve_question(qid, actor="faculty")

    # Direct publish remains strictly blocked while rejected item sits in draft
    with pytest.raises(ValueError, match="Explicit faculty approval"):
        db.publish_draft_quiz(did)

    # Detach rejected item to archive -> publish succeeds with strictly 5 approved questions
    moved = db.detach_rejected_questions(did, actor="faculty")
    assert moved == 1
    code = db.publish_draft_quiz(did)
    assert code.startswith("QF-")

    pub_quiz = db.get_quiz_with_questions(did, published_only=True)
    assert pub_quiz is not None
    assert len(pub_quiz["questions"]) == 5
    pub_qids = {int(q["question_id"]) for q in pub_quiz["questions"]}
    assert qids[0] not in pub_qids


def test_full_closed_loop_32_step_integration() -> None:
    """Verify full closed loop: Course Brain -> Galaxy -> Receipts -> Arena Hints -> DNA -> Adaptive -> Bank Health -> Galaxy."""
    # 1-5: Ingest PDF + Question Bank CSV, verify SHA-256 dedupe & Fill This Gap
    pdf_bytes = _make_sample_pdf_bytes()
    rep1 = ingest_course_material(
        filename="os_notes.pdf",
        raw_bytes=pdf_bytes,
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    assert rep1.ingestion_status == "indexed"
    assert rep1.chunk_count >= 2
    rep_dup = ingest_course_material(
        filename="os_notes_copy.pdf",
        raw_bytes=pdf_bytes,
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    assert rep_dup.already_indexed is True
    assert rep_dup.document_id == rep1.document_id

    csv_bytes = (
        "subject,topic,difficulty,question_text,option_a,option_b,option_c,option_d,correct_option,explanation,concept\n"
        "Operating Systems,Virtual Memory,Easy,What does a TLB cache during address translation?,Recent page-to-frame mappings,Open file descriptors,Scheduler queues,Disk partition tables,A,A TLB caches recent page table mappings in associative hardware.,Paging & TLB\n"
        "Operating Systems,Invalid Row,Easy,Bad?,Same,Same,C,D,E,Short,Bad\n"
    ).encode("utf-8")
    bank_rep = import_question_bank_file(filename="bank.csv", raw_bytes=csv_bytes)
    assert bank_rep.accepted_count == 1
    assert bank_rep.rejected_count == 1
    assert db.get_published_quizzes() == []  # Bank import never exposes to students!

    gx1 = build_knowledge_galaxy(subject_filter="Operating Systems", force_offline_embeddings=True)
    assert gx1.untested_zones

    gap_res = fill_syllabus_gap(
        subject="Operating Systems",
        topic="Deadlocks & Synchronization",
        difficulty="Easy",
        num_questions=5,
        force_mock=True,
        force_offline_embeddings=True,
    )
    assert gap_res.refused is False
    assert gap_res.draft_quiz_id is not None
    draft_qid = int(gap_res.draft_quiz_id)

    # 6-11: Receipts verification, fabricated quote failure, approve & publish
    queue = db.get_receipts_queue(quiz_id=draft_qid)
    assert len(queue) == 5
    ev0 = queue[0]["evidence_list"][0]
    first_chunk_id = int(ev0["chunk_id"])
    bad_ev = verify_quote_against_chunk(
        chunk_id=first_chunk_id,
        quote="completely fabricated nonexistent sentence 999",
        chunk_content=str(ev0.get("chunk_content") or ""),
    )
    assert bad_ev.verified is False
    assert bad_ev.badge_state == "evidence_failed"

    for item in queue:
        db.approve_question(int(item["question_id"]), actor="faculty")
    code = db.publish_draft_quiz(draft_qid)
    assert code.startswith("QF-")

    # 12-20: Student joins, uses Rung 1 & Rung 2 hints, submits -> Raw vs Hint-Adjusted -> Explain my mistake
    pub = db.get_quiz_with_questions(draft_qid, published_only=True)
    assert pub is not None
    qs = pub["questions"]
    h1 = generate_hint_for_rung(qs[0], rung=1, subject="Operating Systems", topic="Deadlocks", force_mock=True)
    h2 = generate_hint_for_rung(qs[1], rung=2, subject="Operating Systems", topic="Deadlocks", force_mock=True)
    h3 = generate_hint_for_rung(qs[2], rung=3, subject="Operating Systems", topic="Deadlocks", force_mock=True)
    assert h1.validation_status in ("valid", "replaced_safe_cue")
    assert h2.validation_status in ("valid", "replaced_safe_cue")
    assert h3.validation_status == "valid"
    assert len(h3.eliminated_options) == 2
    assert qs[2]["correct_option"] in h3.remaining_options

    # Intentionally answer Q0 correct with R1 (0.75 credit), Q1 wrong with R2, Q2..Q4 correct with no hint
    wrong_opt = next(opt for opt in ("A", "B", "C", "D") if opt != qs[1]["correct_option"])
    answers = {
        int(qs[0]["question_id"]): qs[0]["correct_option"],
        int(qs[1]["question_id"]): wrong_opt,
        int(qs[2]["question_id"]): qs[2]["correct_option"],
        int(qs[3]["question_id"]): qs[3]["correct_option"],
        int(qs[4]["question_id"]): qs[4]["correct_option"],
    }
    diagnostics = {
        int(qs[0]["question_id"]): {"hint_level": 1, "confidence": "sure", "time_seconds": 14.0},
        int(qs[1]["question_id"]): {"hint_level": 2, "confidence": "certain", "time_seconds": 18.0},
        int(qs[2]["question_id"]): {"hint_level": 0, "confidence": "certain", "time_seconds": 9.0},
        int(qs[3]["question_id"]): {"hint_level": 0, "confidence": "sure", "time_seconds": 11.0},
        int(qs[4]["question_id"]): {"hint_level": 0, "confidence": "guess", "time_seconds": 6.0},
    }
    aid = db.save_attempt(draft_qid, "Aarav Sharma", answers, diagnostics=diagnostics)
    att = db.get_attempt_details(aid)
    assert att is not None
    assert att["score"] == 4  # Raw unchanged!
    assert att["hint_adjusted_score"] == pytest.approx(3.75)  # 0.75 + 0 + 1 + 1 + 1

    wrong_item = att["per_question"][1]
    rag_exp = explain_mistake_with_rag(
        wrong_item,
        subject="Operating Systems",
        topic="Deadlocks & Synchronization",
        force_mock=True,
    )
    assert rag_exp.status == "grounded"
    assert len(rag_exp.citations) >= 1

    # 21-24: Study Report + Faculty Misconception Radar small-sample warning + Reteach draft
    snap = db.get_student_study_snapshot("Aarav Sharma")
    assert snap["attempt_count"] == 1
    radar = db.get_misconception_radar_data(subject="Operating Systems", min_sample=5)
    assert radar["meets_sample_threshold"] is False
    reteach = build_reteach_quiz_draft(
        subject="Operating Systems",
        target_topic="Deadlocks & Synchronization",
        difficulty="Easy",
        num_questions=5,
        force_mock=True,
    )
    assert reteach["draft_quiz_id"] is not None

    # 25-32: Adaptive session + Daily 5 + Bank Health immutable repair + Galaxy refresh
    pick1 = select_next_adaptive_question(student_name="Aarav Sharma", subject="Operating Systems")
    assert pick1 is not None and pick1["selection_reason"]
    q_pick = pick1["question"]
    update_concept_mastery_estimate(
        student_name="Aarav Sharma",
        subject="Operating Systems",
        concept=str(pick1["concept"]),
        is_correct=False,
        hint_level=0,
        confidence="certain",
    )
    path = build_concept_mastery_path(
        student_name="Aarav Sharma",
        subject="Operating Systems",
        concept=str(pick1["concept"]),
        auto_schedule_daily5=True,
    )
    assert path["scheduled_review_ids"]

    # Add 5 more attempts to trigger Bank Health threshold cleanly & approve immutable repair
    target_qid = int(qs[1]["question_id"])
    orig_stem = str(qs[1]["question_text"])
    for idx in range(5):
        a_map = {int(q["question_id"]): (wrong_opt if int(q["question_id"]) == target_qid else q["correct_option"]) for q in qs}
        db.save_attempt(draft_qid, f"Learner {idx}", a_map)
    recompute_all_item_stats()
    prop = generate_repair_proposal(target_qid, force_mock=True)
    app_res = approve_repair_proposal(
        int(prop["proposal_id"]),
        edited_fields={
            "question_text": "Which refined Coffman deadlock rule preserves historical attempt immutability cleanly?",
            "option_a": qs[1]["option_a"],
            "option_b": qs[1]["option_b"],
            "option_c": qs[1]["option_c"],
            "option_d": qs[1]["option_d"],
            "correct_option": qs[1]["correct_option"],
            "explanation": qs[1]["explanation"] + " Verified clarification.",
        },
        retire_original=True,
    )
    assert app_res["new_question_id"] != target_qid

    # Historical attempt remains bit-for-bit unchanged
    att_after = db.get_attempt_details(aid)
    assert att_after is not None
    assert att_after["per_question"][1]["question_text"] == orig_stem

    # Knowledge Galaxy coverage audit log captured both approval & repair
    gx_final = build_knowledge_galaxy(subject_filter="Operating Systems", force_offline_embeddings=True)
    assert len(gx_final.coverage_history) >= 2


def test_all_empty_and_live_llm_gap_failure_states_in_apptest(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify every workspace handles empty DB cleanly and Course Brain Fill-This-Gap recovers on LLM failure."""
    db.init_db()
    db.init_course_brain_db()

    # Check empty DB across all Student & Faculty destinations
    at = AppTest.from_file(_APP_PATH, default_timeout=25)
    at.session_state["active_role"] = "student"
    for nav_key in (
        "s_nav_home",
        "s_nav_discover",
        "s_nav_adaptive",
        "s_nav_daily5",
        "s_nav_assessments",
        "s_nav_results",
        "s_nav_history",
        "s_nav_progress",
    ):
        at.run()
        assert not at.exception
        at.button(nav_key).click()
    at.run()
    assert not at.exception

    # Switch to Faculty & check all Faculty workspaces on empty DB
    at_fac = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_fac.session_state["active_role"] = "faculty"
    for nav_key in (
        "f_nav_overview",
        "f_nav_create",
        "f_nav_brain",
        "f_nav_bank",
        "f_nav_quizzes",
        "f_nav_assignments",
        "f_nav_analytics",
        "f_nav_radar",
        "f_nav_lab",
    ):
        at_fac.run()
        assert not at_fac.exception
        at_fac.button(nav_key).click()
    at_fac.run()
    assert not at_fac.exception

    # Index material, enable fake failing Live LLM, click Fill This Gap -> friendly error + Switch to Mock recovery!
    ingest_course_material(
        filename="notes.txt",
        raw_bytes=b"Mutual exclusion ensures non-sharable resource locks hold safely during execution.",
        subject="Operating Systems",
        force_offline_embeddings=True,
    )
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-key-999999999999")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    def _boom_client(*args, **kwargs):
        raise llm_service.QuizGenerationError(
            "Simulated timeout talking to Live LLM endpoint.",
            detail="sk-secret-key-999999999999 redacted",
        )

    monkeypatch.setattr(llm_service, "create_llm_client", _boom_client)

    at_gap = AppTest.from_file(_APP_PATH, default_timeout=25)
    at_gap.session_state["active_role"] = "faculty"
    at_gap.session_state["active_workspace"] = "Course Brain"
    at_gap.session_state["workspace"] = "Course Brain"
    at_gap.session_state["course_brain_tab"] = "Knowledge Galaxy"
    at_gap.session_state["user_engine_pref"] = "Live LLM"
    at_gap.session_state["use_mock_mode"] = False
    at_gap.run()
    assert not at_gap.exception

    at_gap.button("cb_gap_fill_btn").click()
    at_gap.run()
    assert not at_gap.exception
    rendered = html.unescape("\n".join(m.value for m in at_gap.markdown))
    assert "Grounded Gap Fill Error" in rendered
    assert "sk-secret-key-999999999999" not in rendered

    at_gap.button("cb_gap_retry_mock_btn").click()
    at_gap.run()
    assert not at_gap.exception
    rendered2 = html.unescape("\n".join(m.value for m in at_gap.markdown))
    assert "Draft Quiz #" in rendered2
