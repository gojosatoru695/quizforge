"""Document ingestion service for Course Brain (`source_documents` & extraction).

Supports PDF (PyMuPDF), DOCX (paragraphs + tables), PPTX (slide text preserving
slide number), TXT, Markdown, CSV, JSON, and XLSX (worksheet name + row ranges)
with SHA-256 deduplication, configurable upload limits, scanned-PDF detection
without OCR invention, and untrusted-text sanitization.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field

import config
import db

SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    "pdf",
    "docx",
    "pptx",
    "txt",
    "md",
    "csv",
    "json",
    "xlsx",
)

try:
    import pymupdf as fitz  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional runtime guard
    fitz = None

try:
    import docx  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional runtime guard
    docx = None

try:
    from pptx import Presentation  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional runtime guard
    Presentation = None

try:
    import openpyxl  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional runtime guard
    openpyxl = None


class ExtractedSegment(BaseModel):
    """Single structural unit extracted from a course document with provenance."""

    text: str
    page_number: int | None = None
    section_title: str | None = None
    source_locator: str


class ExtractionOutcome(BaseModel):
    """Structured parse output prior to chunking and persistence."""

    file_type: str
    page_or_sheet_count: int = 0
    segments: list[ExtractedSegment] = Field(default_factory=list)
    skipped_areas: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class IngestionReport(BaseModel):
    """Complete ingestion summary displayed to Faculty and verified in tests."""

    document_id: int
    original_filename: str
    subject: str
    file_type: str
    file_size: int
    content_sha256: str
    ingestion_status: str
    already_indexed: bool = False
    reindexed: bool = False
    page_or_sheet_count: int = 0
    chunk_count: int = 0
    skipped_areas: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    embedding_space: str = ""
    message: str = ""


def parser_availability() -> dict[str, bool]:
    """Report which file format extractors are available in the active Python environment."""
    return {
        "pdf": fitz is not None,
        "docx": docx is not None,
        "pptx": Presentation is not None,
        "xlsx": openpyxl is not None,
        "txt": True,
        "md": True,
        "csv": True,
        "json": True,
    }


def compute_sha256(raw_bytes: bytes) -> str:
    """Return canonical lowercase SHA-256 hex digest of raw uploaded bytes."""
    return hashlib.sha256(raw_bytes).hexdigest()


def normalize_extracted_text(raw: str) -> str:
    """Normalize line endings and excessive blank space while preserving code/tables/formulas."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    lines = [line.rstrip() for line in text.split("\n")]
    joined = "\n".join(lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def _decode_text_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _extract_pdf(raw_bytes: bytes) -> ExtractionOutcome:
    if fitz is None:
        return ExtractionOutcome(
            file_type="pdf",
            errors=["PyMuPDF (`pymupdf`) is not installed; PDF extraction is unavailable."],
        )

    segments: list[ExtractedSegment] = []
    skipped: list[str] = []
    errors: list[str] = []
    page_count = 0

    try:
        with fitz.open(stream=raw_bytes, filetype="pdf") as pdf_doc:
            page_count = len(pdf_doc)
            if getattr(pdf_doc, "is_encrypted", False):
                return ExtractionOutcome(
                    file_type="pdf",
                    page_or_sheet_count=page_count,
                    errors=["PDF is password-protected / encrypted and cannot be extracted."],
                )
            for idx, page in enumerate(pdf_doc, start=1):
                raw_txt = page.get_text("text") or ""
                cleaned = normalize_extracted_text(raw_txt)
                if not cleaned:
                    skipped.append(f"Page {idx}: no extractable text (scanned/image-only page; OCR skipped)")
                    continue
                first_line = next(
                    (ln.strip("# ").strip() for ln in cleaned.splitlines() if ln.strip()),
                    "",
                )
                sec_title = first_line[:80] if first_line and len(first_line) <= 80 else f"Page {idx}"
                segments.append(
                    ExtractedSegment(
                        text=cleaned,
                        page_number=idx,
                        section_title=sec_title,
                        source_locator=f"Page {idx}",
                    )
                )
    except Exception as exc:
        errors.append(f"PDF parsing failed: {exc}")

    if page_count > 0 and not segments and not errors:
        errors.append(
            "no extractable text found in any PDF page (scanned/image-only document; OCR is disabled in this milestone)."
        )
    return ExtractionOutcome(
        file_type="pdf",
        page_or_sheet_count=page_count,
        segments=segments,
        skipped_areas=skipped,
        errors=errors,
    )


def _extract_docx(raw_bytes: bytes) -> ExtractionOutcome:
    if docx is None:
        return ExtractionOutcome(
            file_type="docx",
            errors=["`python-docx` is not installed; DOCX extraction is unavailable."],
        )

    segments: list[ExtractedSegment] = []
    skipped: list[str] = []
    errors: list[str] = []
    try:
        document = docx.Document(io.BytesIO(raw_bytes))
        current_section = "Document Body"
        buffer: list[str] = []
        sec_idx = 0

        def _flush() -> None:
            nonlocal buffer, sec_idx
            body = normalize_extracted_text("\n".join(buffer))
            buffer = []
            if body:
                sec_idx += 1
                segments.append(
                    ExtractedSegment(
                        text=body,
                        page_number=None,
                        section_title=current_section,
                        source_locator=f"Section: {current_section} (#{sec_idx})",
                    )
                )

        # Preserve document body order across paragraphs and embedded tables.
        from docx.document import Document as _DocxType  # type: ignore[import-untyped]
        from docx.oxml.table import CT_Tbl  # type: ignore[import-untyped]
        from docx.oxml.text.paragraph import CT_P  # type: ignore[import-untyped]
        from docx.table import Table  # type: ignore[import-untyped]
        from docx.text.paragraph import Paragraph  # type: ignore[import-untyped]

        parent_elm = document.element.body if isinstance(document, _DocxType) else document.element.body
        for child in parent_elm.iterchildren():
            if isinstance(child, CT_P):
                para = Paragraph(child, document)
                txt = normalize_extracted_text(para.text)
                if not txt:
                    continue
                style_name = str(getattr(para.style, "name", "") or "").lower()
                if "heading" in style_name or "title" in style_name:
                    _flush()
                    current_section = txt[:90]
                else:
                    buffer.append(txt)
            elif isinstance(child, CT_Tbl):
                tbl = Table(child, document)
                rows_txt: list[str] = []
                for r_idx, row in enumerate(tbl.rows, start=1):
                    cells = [normalize_extracted_text(c.text).replace("\n", " ") for c in row.cells]
                    if any(cells):
                        rows_txt.append(f"Row {r_idx}: " + " | ".join(cells))
                if rows_txt:
                    buffer.append("\n".join(rows_txt))
        _flush()
    except Exception as exc:
        errors.append(f"DOCX parsing failed: {exc}")

    if not segments and not errors:
        errors.append("DOCX contains no extractable paragraphs or table text.")

    return ExtractionOutcome(
        file_type="docx",
        page_or_sheet_count=max(1, len(segments)) if segments else 0,
        segments=segments,
        skipped_areas=skipped,
        errors=errors,
    )


def _extract_pptx(raw_bytes: bytes) -> ExtractionOutcome:
    if Presentation is None:
        return ExtractionOutcome(
            file_type="pptx",
            errors=["`python-pptx` is not installed; PPTX extraction is unavailable."],
        )

    segments: list[ExtractedSegment] = []
    skipped: list[str] = []
    errors: list[str] = []
    slide_count = 0

    try:
        prs = Presentation(io.BytesIO(raw_bytes))
        slide_count = len(prs.slides)
        for s_idx, slide in enumerate(prs.slides, start=1):
            parts: list[str] = []
            title_text = ""
            if getattr(slide.shapes, "title", None) is not None and slide.shapes.title.has_text_frame:
                title_text = normalize_extracted_text(slide.shapes.title.text_frame.text)

            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    txt = normalize_extracted_text(shape.text_frame.text)
                    if txt:
                        parts.append(txt)
                if getattr(shape, "has_table", False):
                    for r_idx, row in enumerate(shape.table.rows, start=1):
                        cells = [normalize_extracted_text(c.text).replace("\n", " ") for c in row.cells]
                        if any(cells):
                            parts.append(f"Row {r_idx}: " + " | ".join(cells))

            if getattr(slide, "has_notes_slide", False) and slide.notes_slide.notes_text_frame:
                notes_txt = normalize_extracted_text(slide.notes_slide.notes_text_frame.text)
                if notes_txt:
                    parts.append(f"Speaker Notes: {notes_txt}")

            combined = normalize_extracted_text("\n".join(dict.fromkeys(parts)))
            if not combined:
                skipped.append(f"Slide {s_idx}: empty or image-only slide (no extractable text)")
                continue

            sec = title_text[:90] if title_text else f"Slide {s_idx}"
            segments.append(
                ExtractedSegment(
                    text=combined,
                    page_number=s_idx,
                    section_title=sec,
                    source_locator=f"Slide {s_idx}: {sec}" if title_text else f"Slide {s_idx}",
                )
            )
    except Exception as exc:
        errors.append(f"PPTX parsing failed: {exc}")

    if slide_count > 0 and not segments and not errors:
        errors.append("no extractable text found across presentation slides.")

    return ExtractionOutcome(
        file_type="pptx",
        page_or_sheet_count=slide_count,
        segments=segments,
        skipped_areas=skipped,
        errors=errors,
    )


def _extract_txt_or_md(raw_bytes: bytes, file_type: str) -> ExtractionOutcome:
    raw_text = _decode_text_bytes(raw_bytes)
    text = normalize_extracted_text(raw_text)
    if not text:
        return ExtractionOutcome(file_type=file_type, errors=["File contains no readable text."])

    if file_type == "md":
        segments: list[ExtractedSegment] = []
        current_heading = "Overview"
        lines_buf: list[str] = []
        section_idx = 0
        for line in text.split("\n"):
            heading_m = re.match(r"^(#{1,4})\s+(.+)$", line)
            if heading_m:
                body = normalize_extracted_text("\n".join(lines_buf))
                lines_buf = []
                if body:
                    section_idx += 1
                    segments.append(
                        ExtractedSegment(
                            text=body,
                            page_number=None,
                            section_title=current_heading,
                            source_locator=f"Section: {current_heading}",
                        )
                    )
                current_heading = heading_m.group(2).strip()[:90]
                lines_buf.append(line)
            else:
                lines_buf.append(line)
        tail = normalize_extracted_text("\n".join(lines_buf))
        if tail:
            segments.append(
                ExtractedSegment(
                    text=tail,
                    page_number=None,
                    section_title=current_heading,
                    source_locator=f"Section: {current_heading}",
                )
            )
        return ExtractionOutcome(
            file_type="md",
            page_or_sheet_count=max(1, len(segments)),
            segments=segments,
        )

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    segments = []
    batch: list[str] = []
    part_idx = 0
    for para in paragraphs:
        batch.append(para)
        if sum(len(x) for x in batch) >= 1200:
            part_idx += 1
            segments.append(
                ExtractedSegment(
                    text="\n\n".join(batch),
                    page_number=None,
                    section_title=f"Part {part_idx}",
                    source_locator=f"Section {part_idx}",
                )
            )
            batch = []
    if batch:
        part_idx += 1
        segments.append(
            ExtractedSegment(
                text="\n\n".join(batch),
                page_number=None,
                section_title=f"Part {part_idx}",
                source_locator=f"Section {part_idx}",
            )
        )
    return ExtractionOutcome(file_type="txt", page_or_sheet_count=max(1, len(segments)), segments=segments)


def _extract_csv(raw_bytes: bytes) -> ExtractionOutcome:
    text = _decode_text_bytes(raw_bytes)
    if not text.strip():
        return ExtractionOutcome(file_type="csv", errors=["CSV file is empty."])

    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return ExtractionOutcome(file_type="csv", errors=["CSV contains no rows."])

    headers = [h.strip() for h in rows[0]]
    data_rows = rows[1:] if len(rows) > 1 else rows
    segments: list[ExtractedSegment] = []
    batch_size = 20
    for start in range(0, len(data_rows), batch_size):
        slice_rows = data_rows[start : start + batch_size]
        lines: list[str] = []
        for offset, row in enumerate(slice_rows):
            row_num = start + offset + (2 if len(rows) > 1 else 1)
            pairs = [
                f"{headers[i] if i < len(headers) and headers[i] else f'col_{i+1}'}={cell.strip()}"
                for i, cell in enumerate(row)
                if cell.strip()
            ]
            if pairs:
                lines.append(f"Row {row_num}: " + " | ".join(pairs))
        if lines:
            end_row = start + len(slice_rows) + (1 if len(rows) > 1 else 0)
            start_row = start + (2 if len(rows) > 1 else 1)
            segments.append(
                ExtractedSegment(
                    text="\n".join(lines),
                    page_number=None,
                    section_title=f"Rows {start_row}-{end_row}",
                    source_locator=f"CSV Rows {start_row}-{end_row}",
                )
            )
    if not segments:
        return ExtractionOutcome(file_type="csv", errors=["CSV contains no non-empty rows."])
    return ExtractionOutcome(file_type="csv", page_or_sheet_count=1, segments=segments)


def _extract_json(raw_bytes: bytes) -> ExtractionOutcome:
    text = _decode_text_bytes(raw_bytes)
    if not text.strip():
        return ExtractionOutcome(file_type="json", errors=["JSON file is empty."])
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return ExtractionOutcome(file_type="json", errors=[f"Invalid JSON: {exc.msg}"])

    segments: list[ExtractedSegment] = []
    if isinstance(parsed, list):
        for idx in range(0, len(parsed), 10):
            slice_items = parsed[idx : idx + 10]
            block = normalize_extracted_text(json.dumps(slice_items, indent=2, ensure_ascii=False))
            segments.append(
                ExtractedSegment(
                    text=block,
                    page_number=None,
                    section_title=f"Records {idx + 1}-{idx + len(slice_items)}",
                    source_locator=f"JSON Records {idx + 1}-{idx + len(slice_items)}",
                )
            )
    elif isinstance(parsed, dict):
        for k, v in parsed.items():
            val_txt = normalize_extracted_text(json.dumps(v, indent=2, ensure_ascii=False))
            segments.append(
                ExtractedSegment(
                    text=f"{k}: {val_txt}",
                    page_number=None,
                    section_title=str(k)[:80],
                    source_locator=f"JSON Key: {str(k)[:80]}",
                )
            )
    else:
        segments.append(
            ExtractedSegment(
                text=str(parsed),
                page_number=None,
                section_title="JSON Scalar",
                source_locator="JSON Value",
            )
        )

    if not segments:
        return ExtractionOutcome(file_type="json", errors=["JSON document contains no content."])
    return ExtractionOutcome(file_type="json", page_or_sheet_count=1, segments=segments)


def _extract_xlsx(raw_bytes: bytes) -> ExtractionOutcome:
    if openpyxl is None:
        return ExtractionOutcome(
            file_type="xlsx",
            errors=["`openpyxl` is not installed; XLSX extraction is unavailable."],
        )

    segments: list[ExtractedSegment] = []
    skipped: list[str] = []
    errors: list[str] = []
    sheet_count = 0

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            sheet_count = len(wb.sheetnames)
            for s_idx, sheet_name in enumerate(wb.sheetnames, start=1):
                ws = wb[sheet_name]
                rows_list: list[str] = []
                for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    vals = [str(cell).strip() if cell is not None else "" for cell in row]
                    if any(vals):
                        rows_list.append(f"Row {r_idx}: " + " | ".join(vals))
                if not rows_list:
                    skipped.append(f"Sheet '{sheet_name}': empty worksheet")
                    continue
                for b_start in range(0, len(rows_list), 25):
                    chunk_rows = rows_list[b_start : b_start + 25]
                    first_r = chunk_rows[0].split(":", 1)[0]
                    last_r = chunk_rows[-1].split(":", 1)[0]
                    segments.append(
                        ExtractedSegment(
                            text="\n".join(chunk_rows),
                            page_number=s_idx,
                            section_title=sheet_name,
                            source_locator=f"Sheet '{sheet_name}' · {first_r}–{last_r}",
                        )
                    )
        finally:
            wb.close()
    except Exception as exc:
        errors.append(f"XLSX parsing failed: {exc}")

    if sheet_count > 0 and not segments and not errors:
        errors.append("Workbook contains no extractable cell text.")

    return ExtractionOutcome(
        file_type="xlsx",
        page_or_sheet_count=sheet_count,
        segments=segments,
        skipped_areas=skipped,
        errors=errors,
    )


def extract_document_segments(filename: str, raw_bytes: bytes) -> ExtractionOutcome:
    """Detect supported extension cleanly and extract located text segments."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in SUPPORTED_EXTENSIONS:
        return ExtractionOutcome(
            file_type=ext or "unknown",
            errors=[
                f"Unsupported file type '.{ext}'. Supported formats: {', '.join(SUPPORTED_EXTENSIONS)}."
            ],
        )

    if len(raw_bytes) == 0:
        return ExtractionOutcome(file_type=ext, errors=["Uploaded file is empty (0 bytes)."])

    max_bytes = config.get_max_upload_bytes()
    if len(raw_bytes) > max_bytes:
        return ExtractionOutcome(
            file_type=ext,
            errors=[
                f"File size ({len(raw_bytes) / (1024 * 1024):.1f} MB) exceeds limit of "
                f"{config.get_max_upload_mb()} MB."
            ],
        )

    if ext == "pdf":
        return _extract_pdf(raw_bytes)
    if ext == "docx":
        return _extract_docx(raw_bytes)
    if ext == "pptx":
        return _extract_pptx(raw_bytes)
    if ext in ("txt", "md"):
        return _extract_txt_or_md(raw_bytes, ext)
    if ext == "csv":
        return _extract_csv(raw_bytes)
    if ext == "json":
        return _extract_json(raw_bytes)
    return _extract_xlsx(raw_bytes)


def ingest_course_material(
    *,
    filename: str,
    raw_bytes: bytes,
    subject: str = "General",
    target_chars: int = 900,
    overlap_chars: int = 150,
    force_reindex: bool = False,
    force_offline_embeddings: bool = False,
    embedding_client: Any | None = None,
    db_path: str | Path | None = None,
) -> IngestionReport:
    """Hash, deduplicate, extract, chunk, persist, and index a course material upload."""
    from services.chunking import chunk_extracted_segments
    from services.embedding_service import get_active_embedding_provider
    from services.vector_store import SQLiteVectorStore

    db.init_course_brain_db(db_path)
    clean_name = Path(filename).name.strip() or "uploaded_material.txt"
    clean_subj = " ".join(subject.strip().split())[:60] or "General"
    file_size = len(raw_bytes)
    sha256_hex = compute_sha256(raw_bytes)
    ext = Path(clean_name).suffix.lower().lstrip(".") or "txt"
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported extension '.{ext}'. Allowed: {', '.join(SUPPORTED_EXTENSIONS)}."
        )

    if file_size > config.get_max_upload_bytes():
        raise ValueError(
            f"File exceeds configured {config.get_max_upload_mb()} MB limit ({file_size} bytes)."
        )

    # Check SHA-256 duplicate before doing extraction/embedding work.
    with db.get_conn(db_path) as conn:
        existing_doc = conn.execute(
            """
            SELECT sd.*, COUNT(sc.chunk_id) AS chunk_count
            FROM source_documents AS sd
            LEFT JOIN source_chunks AS sc ON sc.document_id = sd.document_id
            WHERE sd.content_sha256 = ?
            GROUP BY sd.document_id
            """,
            (sha256_hex,),
        ).fetchone()

    if existing_doc is not None and not force_reindex:
        doc_id = int(existing_doc["document_id"])
        status = str(existing_doc["ingestion_status"])
        return IngestionReport(
            document_id=doc_id,
            original_filename=str(existing_doc["original_filename"]),
            subject=str(existing_doc["subject"]),
            file_type=str(existing_doc["file_type"]),
            file_size=int(existing_doc["file_size"]),
            content_sha256=sha256_hex,
            ingestion_status=status,
            already_indexed=True,
            reindexed=False,
            page_or_sheet_count=int(existing_doc["page_or_sheet_count"]),
            chunk_count=int(existing_doc["chunk_count"]),
            errors=[existing_doc["extraction_error"]] if existing_doc["extraction_error"] else [],
            message=f"Already indexed as '{existing_doc['original_filename']}' (SHA-256 match).",
        )

    outcome = extract_document_segments(clean_name, raw_bytes)
    chunks = chunk_extracted_segments(
        outcome.segments,
        target_chars=target_chars,
        overlap_chars=overlap_chars,
    )

    if not chunks:
        status = "failed"
    elif outcome.skipped_areas or outcome.errors:
        status = "partial"
    else:
        status = "indexed"

    err_summary_parts = list(outcome.errors)
    if outcome.skipped_areas:
        err_summary_parts.append(f"Skipped ({len(outcome.skipped_areas)}): " + "; ".join(outcome.skipped_areas[:5]))
    err_summary = " | ".join(err_summary_parts)[:1000] if err_summary_parts else None

    store = SQLiteVectorStore(db_path=db_path)
    provider = get_active_embedding_provider(
        force_offline=force_offline_embeddings,
        client=embedding_client,
    )
    space = provider.space()
    vectors = provider.embed_texts([c.content for c in chunks]) if chunks else None

    with db.get_conn(db_path) as conn:
        if existing_doc is not None and force_reindex:
            doc_id = int(existing_doc["document_id"])
            # Preserve existing evidence safety: check whether chunks are cited before replacing chunks.
            cited = conn.execute(
                """
                SELECT COUNT(*) FROM question_evidence qe
                INNER JOIN source_chunks sc ON sc.chunk_id = qe.chunk_id
                WHERE sc.document_id = ?
                """,
                (doc_id,),
            ).fetchone()[0]
            if int(cited) > 0:
                # Re-embed existing chunks cleanly rather than violating ON DELETE RESTRICT on evidence!
                existing_chunk_rows = conn.execute(
                    "SELECT chunk_id, content FROM source_chunks WHERE document_id = ? ORDER BY chunk_index ASC",
                    (doc_id,),
                ).fetchall()
                existing_texts = [str(r["content"]) for r in existing_chunk_rows]
                re_vecs = provider.embed_texts(existing_texts) if existing_texts else None
                if re_vecs is not None:
                    store.save_embeddings_in_conn(
                        conn,
                        [int(r["chunk_id"]) for r in existing_chunk_rows],
                        re_vecs,
                        space,
                    )
                conn.execute(
                    "UPDATE source_documents SET subject = ?, ingestion_status = CASE WHEN ingestion_status='archived' THEN 'indexed' ELSE ingestion_status END WHERE document_id = ?",
                    (clean_subj, doc_id),
                )
                return IngestionReport(
                    document_id=doc_id,
                    original_filename=str(existing_doc["original_filename"]),
                    subject=clean_subj,
                    file_type=ext,
                    file_size=file_size,
                    content_sha256=sha256_hex,
                    ingestion_status=status,
                    already_indexed=False,
                    reindexed=True,
                    page_or_sheet_count=outcome.page_or_sheet_count,
                    chunk_count=len(existing_chunk_rows),
                    skipped_areas=outcome.skipped_areas,
                    errors=outcome.errors,
                    embedding_space=space.label(),
                    message=f"Re-indexed embeddings for {len(existing_chunk_rows)} existing chunks (evidence links preserved).",
                )

            conn.execute("DELETE FROM source_chunks WHERE document_id = ?", (doc_id,))
            conn.execute(
                """
                UPDATE source_documents
                SET original_filename = ?, subject = ?, file_type = ?, file_size = ?,
                    page_or_sheet_count = ?, ingestion_status = ?, extraction_error = ?
                WHERE document_id = ?
                """,
                (
                    clean_name,
                    clean_subj,
                    ext,
                    file_size,
                    outcome.page_or_sheet_count,
                    status,
                    err_summary,
                    doc_id,
                ),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO source_documents (
                    original_filename, content_sha256, subject, file_type, file_size,
                    page_or_sheet_count, ingestion_status, extraction_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    sha256_hex,
                    clean_subj,
                    ext,
                    file_size,
                    outcome.page_or_sheet_count,
                    status,
                    err_summary,
                ),
            )
            doc_id = int(cur.lastrowid)

        inserted_chunk_ids: list[int] = []
        for c in chunks:
            c_cur = conn.execute(
                """
                INSERT INTO source_chunks (
                    document_id, chunk_index, page_number, section_title,
                    source_locator, content, content_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    c.chunk_index,
                    c.page_number,
                    c.section_title,
                    c.source_locator,
                    c.content,
                    c.content_sha256,
                ),
            )
            inserted_chunk_ids.append(int(c_cur.lastrowid))

        if vectors is not None and inserted_chunk_ids:
            store.save_embeddings_in_conn(conn, inserted_chunk_ids, vectors, space)

    return IngestionReport(
        document_id=doc_id,
        original_filename=clean_name,
        subject=clean_subj,
        file_type=ext,
        file_size=file_size,
        content_sha256=sha256_hex,
        ingestion_status=status,
        already_indexed=False,
        reindexed=bool(existing_doc is not None and force_reindex),
        page_or_sheet_count=outcome.page_or_sheet_count,
        chunk_count=len(inserted_chunk_ids),
        skipped_areas=outcome.skipped_areas,
        errors=outcome.errors,
        embedding_space=space.label(),
        message=(
            f"Indexed {len(inserted_chunk_ids)} chunk(s) across {outcome.page_or_sheet_count} page/sheet unit(s)."
            if status in ("indexed", "partial")
            else (err_summary or "No extractable content indexed.")
        ),
    )


def list_source_documents(
    *,
    search: str = "",
    subject: str = "",
    status: str = "",
    file_type: str = "",
    include_archived: bool = True,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query indexed course documents with chunk and citation counts."""
    db.init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(sd.original_filename LIKE ? OR sd.subject LIKE ?)")
        params.extend([like, like])
    if subject.strip() and subject != "All subjects":
        clauses.append("sd.subject = ?")
        params.append(subject.strip())
    if status.strip() and status != "All":
        clauses.append("sd.ingestion_status = ?")
        params.append(status.strip())
    elif not include_archived:
        clauses.append("sd.ingestion_status != 'archived'")
    if file_type.strip() and file_type != "All":
        clauses.append("sd.file_type = ?")
        params.append(file_type.strip().lower())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                sd.*,
                COUNT(DISTINCT sc.chunk_id) AS chunk_count,
                COUNT(DISTINCT ce.chunk_id) AS embedded_count,
                (
                    SELECT COUNT(*) FROM question_evidence qe
                    INNER JOIN source_chunks sc2 ON sc2.chunk_id = qe.chunk_id
                    WHERE sc2.document_id = sd.document_id
                ) AS evidence_links
            FROM source_documents AS sd
            LEFT JOIN source_chunks AS sc ON sc.document_id = sd.document_id
            LEFT JOIN chunk_embeddings AS ce ON ce.chunk_id = sc.chunk_id
            {where_sql}
            GROUP BY sd.document_id
            ORDER BY sd.document_id DESC
            """,
            tuple(params),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["created_at_local"] = db.to_local(item.get("created_at"))
        out.append(item)
    return out


def get_document_chunks(document_id: int, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return ordered extracted chunks for one source document."""
    db.init_course_brain_db(db_path)
    with db.get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                sc.chunk_id,
                sc.document_id,
                sc.chunk_index,
                sc.page_number,
                sc.section_title,
                sc.source_locator,
                sc.content,
                sc.content_sha256,
                ce.provider AS emb_provider,
                ce.model AS emb_model,
                ce.dimensions AS emb_dimensions,
                ce.vector_kind AS emb_kind
            FROM source_chunks AS sc
            LEFT JOIN chunk_embeddings AS ce ON ce.chunk_id = sc.chunk_id
            WHERE sc.document_id = ?
            ORDER BY sc.chunk_index ASC
            """,
            (int(document_id),),
        ).fetchall()
    return [dict(r) for r in rows]
