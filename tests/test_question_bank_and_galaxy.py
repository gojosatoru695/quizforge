"""Tests for Question Bank import, near-duplicate flagging, workflow isolation, and Knowledge Galaxy."""

from __future__ import annotations

import html
import io
import json
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pymupdf as fitz
import pytest
from streamlit.testing.v1 import AppTest

import db
from services.document_ingestion import ingest_course_material
from services.knowledge_galaxy import build_knowledge_galaxy, fill_syllabus_gap
from services.question_bank_import import (
    build_sample_csv_template,
    build_sample_json_template,
    import_question_bank_file,
    propose_mcqs_from_pdf_document,
)

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_question_bank_import_row_validation_duplicates_and_student_isolation() -> None:
    csv_text = (
        "subject,topic,difficulty,question_text,option_a,option_b,option_c,option_d,correct_option,explanation,concept,bloom_level,tags,source_reference\n"
        "Operating Systems,Deadlocks,Medium,Which Coffman condition states allocated resources cannot be forcibly reclaimed?,No preemption,Circular wait,Hold and wait,Mutual exclusion,A,No preemption allows resources to be freed only voluntarily by the process holding them.,Deadlocks,Understand,\"deadlocks, os\",OS Ch8 p319\n"
        "Operating Systems,Deadlocks,Easy,Too short,Same,same,Third,Fourth,E,Short,Bad,InvalidBloom,,\n"
        "SQL Fundamentals,Indexes,Easy,Why do B-Tree indexes speed up range queries in relational tables?,Ordered leaf pointers keep range scans logarithmic,They encrypt primary keys,They drop foreign key checks,They eliminate tables,A,B-Tree leaf pages store keys in sorted order allowing fast range traversal.,B-Tree Indexes,Apply,\"sql, btree\",DB Lecture 7\n"
    )
    rep1 = import_question_bank_file(filename="midterm_bank.csv", raw_bytes=csv_text.encode("utf-8"))
    assert rep1.total_rows == 3
    assert rep1.accepted_count == 2
    assert rep1.rejected_count == 1
    assert rep1.rows[1].status == "rejected"
    assert len(rep1.rows[1].errors) >= 2

    # Bank containers MUST NEVER appear in Student Portal!
    assert db.get_published_quizzes() == []
    assert db.get_quiz_with_questions(rep1.saved_quiz_ids[0], published_only=True) is None
    # Yet Question Bank sees both valid items with provenance & source_reference
    bank_items = db.get_question_bank()
    assert len(bank_items) == 2
    assert all(it["provenance"] == "bank_import" for it in bank_items)
    assert all(it["workflow_status"] == "bank" for it in bank_items)

    # Re-importing exact match skips; importing near-duplicate flags for review instead of merging
    json_payload = json.dumps(
        [
            {
                "subject": "Operating Systems",
                "topic": "Deadlocks",
                "difficulty": "Medium",
                "question_text": "Which Coffman condition states allocated resources cannot be forcibly reclaimed?",
                "option_a": "No preemption",
                "option_b": "Circular wait",
                "option_c": "Hold and wait",
                "option_d": "Mutual exclusion",
                "correct_option": "A",
                "explanation": "No preemption allows resources to be freed only voluntarily by the holding process.",
            },
            {
                "subject": "Operating Systems",
                "topic": "Deadlocks",
                "difficulty": "Medium",
                "question_text": "Which Coffman condition states resources already allocated cannot be forcibly taken away?",
                "option_a": "No preemption",
                "option_b": "Circular wait",
                "option_c": "Hold and wait",
                "option_d": "Mutual exclusion",
                "correct_option": "A",
                "explanation": "No preemption stops forced resource revocation until the owning process finishes.",
            },
        ]
    ).encode("utf-8")
    rep2 = import_question_bank_file(filename="second.json", raw_bytes=json_payload, near_duplicate_threshold=0.65)
    assert rep2.exact_duplicate_count == 1
    assert rep2.near_duplicate_count == 1
    assert rep2.rows[1].status == "near_duplicate_review"
    flagged = [it for it in db.get_question_bank() if it["duplicate_flag"]]
    assert len(flagged) == 1
    assert flagged[0]["review_status"] == "needs_review"


def test_question_bank_xlsx_and_templates_parse_cleanly() -> None:
    tmpl_csv = build_sample_csv_template()
    rep_csv = import_question_bank_file(filename="sample.csv", raw_bytes=tmpl_csv.encode("utf-8"))
    assert rep_csv.accepted_count == 2

    tmpl_json = build_sample_json_template()
    rep_json = import_question_bank_file(filename="sample.json", raw_bytes=tmpl_json.encode("utf-8"))
    assert rep_json.accepted_count == 1

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data Structures"
    ws.append(["subject", "topic", "difficulty", "question_text", "option_a", "option_b", "option_c", "option_d", "correct_option", "explanation"])
    ws.append(["Data Structures", "Heaps", "Easy", "What is the time complexity of extracting the minimum key from a binary min-heap?", "O(log n)", "O(1)", "O(n^2)", "O(n log n)", "A", "Re-heapifying after removing the root takes logarithmic height steps."])
    buf = io.BytesIO()
    wb.save(buf)
    rep_xlsx = import_question_bank_file(filename="ds_bank.xlsx", raw_bytes=buf.getvalue())
    assert rep_xlsx.accepted_count == 1


def test_optional_llm_pdf_proposal_requires_live_and_remains_unapproved() -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Page 1: B-Trees keep height balanced at O(log n) for disk block lookups.")
    pdf_bytes = doc.tobytes()
    doc.close()

    rep = ingest_course_material(filename="btree.pdf", raw_bytes=pdf_bytes, subject="Data Structures")

    class FakeCompletions:
        def create(self, **kwargs):
            payload = {
                "proposed_items": [
                    {
                        "source_chunk_id": 1,
                        "difficulty": "Easy",
                        "question_text": "What asymptotic height does a balanced B-Tree guarantee for n keys?",
                        "option_a": "O(log n)",
                        "option_b": "O(n^2)",
                        "option_c": "O(2^n)",
                        "option_d": "O(n!)",
                        "correct_option": "A",
                        "explanation": "Balanced branching keeps B-Tree height logarithmic in n.",
                        "concept": "B-Tree Height",
                        "bloom_level": "Remember",
                    }
                ]
            }
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    items, errs = propose_mcqs_from_pdf_document(
        document_id=rep.document_id,
        subject="Data Structures",
        topic="B-Trees",
        client=fake_client,
    )
    assert not errs
    assert len(items) == 1
    assert items[0]["review_status"] == "needs_review"
    assert items[0]["provenance"] == "ai_draft"
    assert "Page 1" in items[0]["source_reference"]


def test_knowledge_galaxy_empty_stable_projection_and_gap_fill_refusal_vs_success() -> None:
    # 1. Empty state clean
    empty_vm = build_knowledge_galaxy()
    assert empty_vm.nodes == []
    assert empty_vm.untested_zones == []

    # 2. Gap fill with ZERO retrieved course materials MUST refuse cleanly
    refused = fill_syllabus_gap(subject="Quantum Physics", topic="Bell Inequalities")
    assert refused.refused is True
    assert refused.draft_quiz_id is None
    assert "never invents" in refused.refusal_reason.lower()

    # 3. Ingest two materials -> verify stable deterministic PCA coordinates & untested zones
    ingest_course_material(
        filename="rag_architecture.md",
        raw_bytes=(
            b"# Hybrid Retrieval Architecture\n"
            b"Reciprocal Rank Fusion merges keyword BM25 rankings with cosine vector rankings.\n\n"
            b"# Grounding Receipts\n"
            b"Every generated draft question must store chunk IDs and verbatim evidence quotes.\n"
        ),
        subject="LLM Fundamentals",
    )
    vm1 = build_knowledge_galaxy()
    vm2 = build_knowledge_galaxy()
    assert vm1.is_semantic_projection is False
    assert "Not Semantic" in vm1.projection_mode
    assert [(n.node_id, n.x, n.y) for n in vm1.nodes] == [(n.node_id, n.x, n.y) for n in vm2.nodes]
    assert len(vm1.untested_zones) >= 1

    # 4. Fill this gap saves a draft with question_evidence AND hides draft from Student Portal
    gap_res = fill_syllabus_gap(
        subject="LLM Fundamentals",
        topic="Hybrid Retrieval Architecture",
        difficulty="Easy",
        num_questions=5,
    )
    assert gap_res.refused is False
    assert gap_res.draft_quiz_id is not None
    assert len(gap_res.generated_questions) == 5
    assert db.get_published_quizzes() == []  # Draft stays hidden from Student Portal!
    evs = db.get_question_evidence_details(gap_res.generated_questions[0]["question_id"])
    assert len(evs) == 1
    assert evs[0]["original_filename"] == "rag_architecture.md"

    # Unapproved grounded draft MUST NOT auto-approve or publish prematurely
    with pytest.raises(ValueError, match="Explicit faculty approval"):
        db.publish_draft_quiz(int(gap_res.draft_quiz_id))

    # Explicit faculty approval clears the gate, then publishing transitions cleanly to Student Portal
    for q_row in gap_res.generated_questions:
        db.approve_question(int(q_row["question_id"]), actor="faculty")
    code = db.publish_draft_quiz(int(gap_res.draft_quiz_id))
    assert code.startswith("QF-")
    assert len(db.get_published_quizzes()) == 1


def test_course_brain_ui_smoke_and_retrieval_inspector_renders_in_apptest() -> None:
    ingest_course_material(
        filename="os_intro.md",
        raw_bytes=b"# Virtual Memory Paging\nTLB caches recent virtual-to-physical address translations cleanly.\n",
        subject="Operating Systems",
    )
    at = AppTest.from_file(_APP_PATH, default_timeout=20)
    at.session_state["active_role"] = "faculty"
    at.session_state["active_workspace"] = "Course Brain"
    at.session_state["workspace"] = "Course Brain"
    at.run()
    assert not at.exception
    assert "Course Brain & Knowledge Galaxy" in html.unescape("\n".join(m.value for m in at.markdown))

    for sub in ("Question Bank Import", "Knowledge Galaxy", "Retrieval Inspector"):
        ctrl = next(el for el in at.segmented_control if getattr(el, "key", None) == "course_brain_tab")
        ctrl.set_value(sub)
        at.run()
        assert not at.exception, f"Sub-view {sub} failed: {at.exception}"

    # Run Retrieval Inspector search cleanly
    at.text_input("cb_ret_query").set_value("TLB virtual physical translations")
    at.button("cb_ret_run_btn").click()
    at.run()
    assert not at.exception
    assert "OFFLINE LEXICAL" in html.unescape("\n".join(m.value for m in at.markdown))
