"""Heading- and page-aware overlapping text chunker for Course Brain."""

from __future__ import annotations

import hashlib
import re

from pydantic import BaseModel

from services.document_ingestion import ExtractedSegment


class ChunkRecord(BaseModel):
    """Single overlapping retrieval chunk preserving structural provenance."""

    chunk_index: int
    page_number: int | None = None
    section_title: str | None = None
    source_locator: str
    content: str
    content_sha256: str


def _split_long_text(text: str, target_chars: int, overlap_chars: int) -> list[str]:
    """Split an oversized block cleanly near paragraph, sentence, or word boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= target_chars:
        return [cleaned]

    step_floor = max(80, target_chars - overlap_chars)
    pieces: list[str] = []
    start = 0
    total_len = len(cleaned)

    while start < total_len:
        end = min(total_len, start + target_chars)
        if end < total_len:
            window = cleaned[start:end]
            # Prefer natural split boundary in the second half of the window.
            split_rel = -1
            for sep in ("\n\n", "\n", ". ", "; ", " "):
                pos = window.rfind(sep, len(window) // 2)
                if pos != -1:
                    split_rel = pos + len(sep)
                    break
            if split_rel > 0:
                end = start + split_rel

        piece = cleaned[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= total_len:
            break
        next_start = max(start + step_floor, end - overlap_chars)
        if next_start <= start:
            next_start = end
        start = next_start
    return pieces


def chunk_extracted_segments(
    segments: list[ExtractedSegment],
    *,
    target_chars: int = 900,
    overlap_chars: int = 150,
) -> list[ChunkRecord]:
    """Chunk segments while preserving page, slide, worksheet, and heading provenance."""
    target = max(250, min(int(target_chars), 4000))
    overlap = max(0, min(int(overlap_chars), target // 2))

    records: list[ChunkRecord] = []
    chunk_counter = 0

    for seg in segments:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", seg.text.strip()) if p.strip()]
        if not paragraphs:
            continue

        group: list[str] = []
        group_len = 0
        part_num = 0

        def _emit_group() -> None:
            nonlocal group, group_len, chunk_counter, part_num
            joined = "\n\n".join(group).strip()
            group = []
            group_len = 0
            if not joined:
                return
            for piece in _split_long_text(joined, target, overlap):
                part_num += 1
                locator = seg.source_locator
                if seg.section_title and seg.section_title not in locator:
                    locator = f"{locator} · {seg.section_title}"
                if part_num > 1:
                    locator = f"{locator} (Part {part_num})"
                digest = hashlib.sha256(piece.encode("utf-8")).hexdigest()
                records.append(
                    ChunkRecord(
                        chunk_index=chunk_counter,
                        page_number=seg.page_number,
                        section_title=seg.section_title,
                        source_locator=locator[:180],
                        content=piece,
                        content_sha256=digest,
                    )
                )
                chunk_counter += 1

        for para in paragraphs:
            if len(para) > target:
                if group:
                    _emit_group()
                for piece in _split_long_text(para, target, overlap):
                    part_num += 1
                    locator = seg.source_locator
                    if seg.section_title and seg.section_title not in locator:
                        locator = f"{locator} · {seg.section_title}"
                    if part_num > 1:
                        locator = f"{locator} (Part {part_num})"
                    digest = hashlib.sha256(piece.encode("utf-8")).hexdigest()
                    records.append(
                        ChunkRecord(
                            chunk_index=chunk_counter,
                            page_number=seg.page_number,
                            section_title=seg.section_title,
                            source_locator=locator[:180],
                            content=piece,
                            content_sha256=digest,
                        )
                    )
                    chunk_counter += 1
                continue

            if group and (group_len + len(para) + 2 > target):
                tail_context = group[-1][-overlap:] if overlap > 0 else ""
                _emit_group()
                if tail_context and len(tail_context) >= 40 and (len(tail_context) + len(para) + 2 <= target):
                    group = [tail_context]
                    group_len = len(tail_context)

            group.append(para)
            group_len += len(para) + 2

        if group:
            _emit_group()

    return records
