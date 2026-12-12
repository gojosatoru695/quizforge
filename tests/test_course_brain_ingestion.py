"""Tests for Course Brain document ingestion, parsers, chunking, SHA-256 dedupe, and evidence delete protection."""

from __future__ import annotations

import io
import json

import docx
import openpyxl
from pptx import Presentation
import pymupdf as fitz
import pytest

import db
from services.chunking import chunk_extracted_segments
from services.document_ingestion import (
    ExtractedSegment,
    extract_document_segments,
    get_document_chunks,
    ingest_course_material,
    list_source_documents,
    parser_availability,
)


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for txt in pages:
        page = doc.new_page()
        if txt:
            page.insert_text((72, 72), txt)
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_docx_bytes() -> bytes:
    d = docx.Document()
    d.add_heading("Virtual Memory Architecture", level=1)
    d.add_paragraph("Paging divides physical memory into fixed-size frames and logical memory into pages.")
    tbl = d.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Component"
    tbl.cell(0, 1).text = "Purpose"
    tbl.cell(1, 0).text = "TLB"
    tbl.cell(1, 1).text = "Caches recent virtual-to-physical page translations"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_pptx_bytes() -> bytes:
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "Process States & PCB"
    slide1.placeholders[1].text = "A Process Control Block tracks state, program counter, and CPU registers."
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])  # Blank slide
    _ = slide2
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SQL Joins"
    ws.append(["Join Type", "Behavior"])
    ws.append(["INNER JOIN", "Returns only matching rows across both tables"])
    ws2 = wb.create_sheet("EmptySheet")
    _ = ws2
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parsers_cover_all_supported_formats_and_preserve_locators() -> None:
    avail = parser_availability()
    assert all(avail.values())

    pdf_out = extract_document_segments("notes.pdf", _make_pdf_bytes(["Deadlocks require mutual exclusion.", "Semaphores enforce mutual exclusion cleanly."]))
    assert pdf_out.page_or_sheet_count == 2
    assert len(pdf_out.segments) == 2
    assert pdf_out.segments[0].page_number == 1
    assert "Page 2" in pdf_out.segments[1].source_locator

    docx_out = extract_document_segments("syllabus.docx", _make_docx_bytes())
    assert not docx_out.errors
    assert any("TLB" in seg.text and "Caches recent" in seg.text for seg in docx_out.segments)
    assert any("Virtual Memory Architecture" in (seg.section_title or "") for seg in docx_out.segments)

    pptx_out = extract_document_segments("slides.pptx", _make_pptx_bytes())
    assert pptx_out.page_or_sheet_count == 2
    assert len(pptx_out.segments) == 1
    assert pptx_out.segments[0].page_number == 1
    assert "Slide 1" in pptx_out.segments[0].source_locator
    assert any("Slide 2" in sk for sk in pptx_out.skipped_areas)

    md_out = extract_document_segments(
        "guide.md",
        b"# Hashing\nBuckets resolve collisions with separate chaining.\n\n## Load Factor\nResize when alpha exceeds 0.75.\n",
    )
    assert len(md_out.segments) == 2
    assert md_out.segments[1].section_title == "Load Factor"

    txt_out = extract_document_segments("raw.txt", b"SELECT DISTINCT eliminates duplicate rows cleanly.\n\nCode: `x = a / b`")
    assert len(txt_out.segments) == 1
    assert "`x = a / b`" in txt_out.segments[0].text

    csv_out = extract_document_segments("terms.csv", b"term,definition\nACID,Atomicity Consistency Isolation Durability\n")
    assert "CSV Rows 2-2" in csv_out.segments[0].source_locator
    assert "ACID" in csv_out.segments[0].text

    json_out = extract_document_segments("records.json", json.dumps([{"topic": "B-Trees", "order": 4}]).encode("utf-8"))
    assert "JSON Records 1-1" in json_out.segments[0].source_locator

    xlsx_out = extract_document_segments("workbook.xlsx", _make_xlsx_bytes())
    assert xlsx_out.page_or_sheet_count == 2
    assert len(xlsx_out.segments) == 1
    assert "SQL Joins" in xlsx_out.segments[0].source_locator
    assert any("EmptySheet" in sk for sk in xlsx_out.skipped_areas)


def test_scanned_and_partial_pdf_never_invents_text_or_marks_fully_indexed() -> None:
    scanned_bytes = _make_pdf_bytes(["", ""])
    rep_fail = ingest_course_material(filename="scanned.pdf", raw_bytes=scanned_bytes, subject="OS")
    assert rep_fail.ingestion_status == "failed"
    assert rep_fail.chunk_count == 0
    assert any("no extractable text" in e.lower() for e in rep_fail.errors)

    partial_bytes = _make_pdf_bytes(["Virtual memory uses page tables for logical-to-physical translation.", ""])
    rep_partial = ingest_course_material(filename="mixed.pdf", raw_bytes=partial_bytes, subject="OS")
    assert rep_partial.ingestion_status == "partial"
    assert rep_partial.chunk_count >= 1
    assert any("Page 2: no extractable text" in s for s in rep_partial.skipped_areas)


def test_sha256_duplicate_detection_and_safe_reindex() -> None:
    raw = b"# Binary Search Trees\nIn-order traversal yields sorted keys cleanly in O(n) time.\n"
    first = ingest_course_material(filename="bst_notes.md", raw_bytes=raw, subject="Data Structures")
    assert first.ingestion_status == "indexed"
    assert not first.already_indexed
    assert first.chunk_count == 1

    second = ingest_course_material(filename="bst_copy.md", raw_bytes=raw, subject="Data Structures")
    assert second.already_indexed is True
    assert second.document_id == first.document_id
    assert len(list_source_documents()) == 1

    reidx = ingest_course_material(
        filename="bst_notes.md",
        raw_bytes=raw,
        subject="Data Structures",
        force_reindex=True,
    )
    assert reidx.already_indexed is False
    assert reidx.reindexed is True
    assert reidx.document_id == first.document_id


def test_chunk_boundaries_overlap_and_preserve_locators() -> None:
    para = "First sentence establishes database normalization in 3NF. " * 12
    segs = [ExtractedSegment(text=para, page_number=4, section_title="Normalization", source_locator="Page 4")]
    chunks = chunk_extracted_segments(segs, target_chars=320, overlap_chars=60)
    assert len(chunks) >= 2
    assert all(c.page_number == 4 for c in chunks)
    assert all("Normalization" in c.source_locator for c in chunks)
    assert chunks[0].chunk_index == 0 and chunks[1].chunk_index == 1


def test_evidence_restrict_blocks_source_deletion_until_archived_or_detached() -> None:
    rep = ingest_course_material(
        filename="acid_notes.md",
        raw_bytes=b"# ACID Transactions\nAtomicity ensures transactions commit completely or roll back completely.\n",
        subject="SQL Fundamentals",
    )
    chunks = get_document_chunks(rep.document_id)
    assert len(chunks) == 1
    cid = int(chunks[0]["chunk_id"])

    # Attach grounded draft question receipt citing chunk
    saved = db.save_grounded_draft_quiz(
        subject="SQL Fundamentals",
        topic="ACID Transactions",
        difficulty="Easy",
        questions=[
            {
                "question_text": "Which ACID property ensures partial transaction effects never persist on crash?",
                "option_a": "Atomicity",
                "option_b": "Redundancy",
                "option_c": "Concurrency",
                "option_d": "Partitioning",
                "correct_option": "A",
                "explanation": "Atomicity guarantees all-or-nothing execution across failures.",
                "concept": "ACID Transactions",
                "bloom_level": "Remember",
                "evidence_refs": [
                    {
                        "chunk_id": cid,
                        "evidence_quote": "Atomicity ensures transactions commit completely or roll back completely.",
                        "verification_method": "exact_substring",
                    }
                ],
            }
        ],
        mode="MOCK_MODE",
        model_used="test-grounder",
        validation_status="OFFLINE_CHUNK_GROUNDED",
        latency_ms=5,
        raw_json="{}",
    )
    assert saved["quiz_id"] > 0

    deleted, msg = db.delete_source_document(rep.document_id)
    assert deleted is False
    assert "blocked" in msg.lower()
    assert len(db.get_source_evidence_links(rep.document_id)) == 1

    # Archiving preserves document & question evidence cleanly
    assert db.archive_source_document(rep.document_id) is True
    assert len(db.get_question_evidence_details(saved["question_ids"][0])) == 1

    # Draft-only evidence can be explicitly detached and then deleted cleanly
    detached = db.detach_draft_evidence_for_document(rep.document_id)
    assert detached == 1
    deleted_after, _ = db.delete_source_document(rep.document_id)
    assert deleted_after is True
