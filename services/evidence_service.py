"""Deterministic verbatim-quote verification, source highlight spans, and style example selection."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel

import db
from schemas import ReceiptBadgeState
from services.question_bank_import import stem_similarity

_MIN_VERIFIED_QUOTE_CHARS = 12


def normalize_quote_text(text: str | None) -> str:
    """Collapse whitespace, trim outer quotes, and fold case for exact-substring checks."""
    cleaned = " ".join(str(text or "").strip().split())
    cleaned = cleaned.strip("\"'`")
    cleaned = " ".join(cleaned.split())
    return cleaned.casefold()


def _normalized_with_char_map(raw_text: str) -> tuple[str, list[int]]:
    """Build normalized whitespace-collapsed lowercase text + original char index mapping."""
    chars: list[str] = []
    idx_map: list[int] = []
    in_space = True
    for orig_idx, ch in enumerate(raw_text):
        if ch.isspace():
            if not in_space and chars:
                chars.append(" ")
                idx_map.append(orig_idx)
                in_space = True
        else:
            chars.append(ch.casefold())
            idx_map.append(orig_idx)
            in_space = False
    if chars and chars[-1] == " ":
        chars.pop()
        idx_map.pop()
    return "".join(chars), idx_map


def find_highlight_span(chunk_content: str, quote: str) -> tuple[int, int] | None:
    """Return `(start, end)` character slice in raw `chunk_content` if normalized quote matches verbatim."""
    raw = str(chunk_content or "")
    norm_quote = normalize_quote_text(quote)
    if len(norm_quote) < _MIN_VERIFIED_QUOTE_CHARS:
        return None
    norm_chunk, idx_map = _normalized_with_char_map(raw)
    if not norm_chunk or not idx_map:
        return None
    pos = norm_chunk.find(norm_quote)
    if pos == -1:
        return None
    end_norm_idx = pos + len(norm_quote) - 1
    if end_norm_idx >= len(idx_map):
        return None
    return idx_map[pos], idx_map[end_norm_idx] + 1


class EvidenceVerificationResult(BaseModel):
    """Structured result of checking a candidate's evidence quote against stored SQLite chunks."""

    chunk_id: int | None = None
    verified: bool = False
    verification_method: str = "fuzzy_token"
    badge_state: ReceiptBadgeState = "evidence_missing"
    evidence_quote: str = ""
    chunk_content: str = ""
    source_locator: str = ""
    document_id: int | None = None
    original_filename: str = ""
    document_status: str = ""
    highlight_start: int | None = None
    highlight_end: int | None = None
    failure_reason: str = ""


def verify_quote_against_chunk(
    *,
    chunk_id: int | None,
    quote: str | None,
    chunk_content: str | None,
    document_id: int | None = None,
    original_filename: str = "",
    source_locator: str = "",
    document_status: str = "indexed",
) -> EvidenceVerificationResult:
    """Verify verbatim quote inclusion in chunk text without inventing citations or fuzzy passes."""
    cleaned_quote = " ".join(str(quote or "").strip().split())
    if chunk_id is None or not chunk_content:
        return EvidenceVerificationResult(
            chunk_id=chunk_id,
            verified=False,
            verification_method="fuzzy_token",
            badge_state="evidence_missing",
            evidence_quote=cleaned_quote,
            chunk_content=str(chunk_content or ""),
            source_locator=source_locator,
            document_id=document_id,
            original_filename=original_filename,
            document_status=document_status,
            failure_reason="Cited source chunk was not provided or does not exist in SQLite.",
        )

    if len(normalize_quote_text(cleaned_quote)) < _MIN_VERIFIED_QUOTE_CHARS:
        return EvidenceVerificationResult(
            chunk_id=int(chunk_id),
            verified=False,
            verification_method="fuzzy_token",
            badge_state="evidence_failed",
            evidence_quote=cleaned_quote,
            chunk_content=chunk_content,
            source_locator=source_locator,
            document_id=document_id,
            original_filename=original_filename,
            document_status=document_status,
            failure_reason=(
                f"Evidence quote must be at least {_MIN_VERIFIED_QUOTE_CHARS} characters of verbatim source text."
            ),
        )

    span = find_highlight_span(chunk_content, cleaned_quote)
    if span is not None:
        start, end = span
        exact_slice = chunk_content[start:end]
        return EvidenceVerificationResult(
            chunk_id=int(chunk_id),
            verified=True,
            verification_method="exact_substring",
            badge_state="evidence_verified",
            evidence_quote=exact_slice.strip() or cleaned_quote,
            chunk_content=chunk_content,
            source_locator=source_locator,
            document_id=document_id,
            original_filename=original_filename,
            document_status=document_status,
            highlight_start=start,
            highlight_end=end,
            failure_reason="",
        )

    return EvidenceVerificationResult(
        chunk_id=int(chunk_id),
        verified=False,
        verification_method="fuzzy_token",
        badge_state="evidence_failed",
        evidence_quote=cleaned_quote,
        chunk_content=chunk_content,
        source_locator=source_locator,
        document_id=document_id,
        original_filename=original_filename,
        document_status=document_status,
        failure_reason="Quoted text does not appear verbatim inside the cited source chunk.",
    )


def verify_evidence_for_candidate(
    *,
    cited_chunk_ids: Sequence[int] | None,
    quote: str | None,
    retrieved_chunks: Sequence[Any],
) -> EvidenceVerificationResult:
    """Verify a generated candidate's quote against cited chunk(s), checking attached chunks strictly."""
    chunk_by_id: dict[int, Any] = {}
    for ch in retrieved_chunks:
        cid = int(ch["chunk_id"] if isinstance(ch, dict) else ch.chunk_id)
        chunk_by_id[cid] = ch

    def _field(obj: Any, name: str, default: Any = "") -> Any:
        return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)

    if not chunk_by_id:
        return EvidenceVerificationResult(
            chunk_id=None,
            verified=False,
            verification_method="fuzzy_token",
            badge_state="evidence_missing",
            evidence_quote=" ".join(str(quote or "").strip().split()),
            failure_reason="No retrieved course chunks were attached for verification.",
        )

    ordered_ids: list[int] = []
    for raw_id in cited_chunk_ids or []:
        try:
            cid = int(raw_id)
            if cid in chunk_by_id and cid not in ordered_ids:
                ordered_ids.append(cid)
        except (TypeError, ValueError):
            continue

    if not cited_chunk_ids:
        return EvidenceVerificationResult(
            chunk_id=None,
            verified=False,
            verification_method="fuzzy_token",
            badge_state="evidence_missing",
            evidence_quote=" ".join(str(quote or "").strip().split()),
            failure_reason="Candidate did not cite any source chunk_id.",
        )

    if not ordered_ids:
        return EvidenceVerificationResult(
            chunk_id=None,
            verified=False,
            verification_method="fuzzy_token",
            badge_state="evidence_failed",
            evidence_quote=" ".join(str(quote or "").strip().split()),
            failure_reason=f"Cited chunk_id(s) {list(cited_chunk_ids)} were not among the retrieved course chunks.",
        )

    for cid in ordered_ids:
        ch = chunk_by_id[cid]
        res = verify_quote_against_chunk(
            chunk_id=cid,
            quote=quote,
            chunk_content=str(_field(ch, "content", "")),
            document_id=int(_field(ch, "document_id", 0) or 0) or None,
            original_filename=str(_field(ch, "original_filename", "")),
            source_locator=str(_field(ch, "source_locator", "")),
            document_status=str(_field(ch, "document_status", "indexed") or "indexed"),
        )
        if res.verified:
            return res

    primary_cid = ordered_ids[0]

    primary_ch = chunk_by_id[primary_cid]
    return verify_quote_against_chunk(
        chunk_id=primary_cid,
        quote=quote,
        chunk_content=str(_field(primary_ch, "content", "")),
        document_id=int(_field(primary_ch, "document_id", 0) or 0) or None,
        original_filename=str(_field(primary_ch, "original_filename", "")),
        source_locator=str(_field(primary_ch, "source_locator", "")),
        document_status=str(_field(primary_ch, "document_status", "indexed") or "indexed"),
    )


def verify_stored_question_evidence(
    question_id: int,
    *,
    db_path: str | Path | None = None,
) -> list[EvidenceVerificationResult]:
    """Re-verify stored `question_evidence` rows against `source_chunks` on demand."""
    rows = db.get_question_evidence_details(question_id, db_path=db_path)
    results: list[EvidenceVerificationResult] = []
    for row in rows:
        results.append(
            verify_quote_against_chunk(
                chunk_id=int(row["chunk_id"]),
                quote=str(row["evidence_quote"]),
                chunk_content=str(row["chunk_content"]),
                document_id=int(row["document_id"]),
                original_filename=str(row["original_filename"]),
                source_locator=str(row.get("source_locator") or row.get("receipt_locator") or ""),
                document_status=str(row.get("ingestion_status") or "indexed"),
            )
        )
    return results


def compute_receipt_badge(
    *,
    evidence_status: str | None,
    review_status: str | None,
    verification_method: str | None = None,
) -> tuple[ReceiptBadgeState, str]:
    """Map persistent question flags to the 4 official UI Receipt badge states."""
    if str(review_status or "") == "approved" and str(evidence_status or "") in (
        "faculty_approved",
        "evidence_verified",
    ):
        return "faculty_approved", "Faculty approved"
    if str(evidence_status or "") == "faculty_approved":
        return "faculty_approved", "Faculty approved"
    if str(evidence_status or "") == "evidence_verified" or str(verification_method or "") == "exact_substring":
        return "evidence_verified", "Evidence verified"
    if str(evidence_status or "") == "evidence_failed":
        return "evidence_failed", "Evidence check failed"
    return "evidence_missing", "Evidence missing"


def get_nearest_approved_style_examples(
    *,
    subject: str,
    topic: str,
    exclude_stems: Sequence[str] = (),
    limit: int = 3,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Select up to 3 nearest approved bank/published questions purely as few-shot style exemplars."""
    pool = db.get_approved_style_candidates(subject, limit=40, db_path=db_path)
    if not pool:
        return []

    target_tokens = set(re.findall(r"[a-z0-9]{2,}", f"{subject} {topic}".lower()))
    ranked: list[tuple[float, dict[str, Any]]] = []
    for item in pool:
        stem = str(item["question_text"])
        if any(stem_similarity(stem, ex) >= 0.60 for ex in exclude_stems):
            continue
        cand_tokens = set(re.findall(r"[a-z0-9]{2,}", f"{item.get('topic', '')} {stem}".lower()))
        overlap = len(target_tokens & cand_tokens) / max(1, len(target_tokens | cand_tokens))
        sim_topic = stem_similarity(topic, f"{item.get('topic', '')} {item.get('concept', '')}")
        score = round(0.65 * sim_topic + 0.35 * overlap, 4)
        ranked.append((score, item))

    ranked.sort(key=lambda pair: (-pair[0], int(pair[1]["question_id"])))
    return [row for _, row in ranked[: max(0, int(limit))]]
