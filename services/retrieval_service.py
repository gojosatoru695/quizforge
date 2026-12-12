"""Hybrid SQLite FTS5 + same-space Vector cosine retrieval with Reciprocal Rank Fusion."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import re
import sqlite3
from typing import Any

from pydantic import BaseModel, Field

import db
from schemas import RetrievalChunkHit
from services.embedding_service import EmbeddingSpace, get_active_embedding_provider
from services.vector_store import SQLiteVectorStore


class RetrievalOutcome(BaseModel):
    """Full structured retrieval bundle for Knowledge Galaxy & Retrieval Inspector."""

    query: str
    retrieval_mode: str
    fts_used: bool
    vector_mode: str
    embedding_space_label: str
    compatible_vector_count: int = 0
    incompatible_vector_count: int = 0
    warning: str = ""
    hits: list[RetrievalChunkHit] = Field(default_factory=list)


def _fts_query_expression(query: str) -> str:
    """Convert raw query string into a safe FTS5 OR expression with no syntax injection."""
    tokens = [tok for tok in re.findall(r"[a-zA-Z0-9_]{2,}", query.lower())]
    if not tokens:
        return ""
    unique = list(dict.fromkeys(tokens))[:16]
    return " OR ".join(f'"{t}"' for t in unique)


def _keyword_search_fts5(
    conn: sqlite3.Connection,
    query: str,
    *,
    subject: str | None = None,
    document_ids: Sequence[int] | None = None,
    limit: int = 20,
) -> tuple[list[tuple[int, float]], bool]:
    """Run SQLite FTS5 BM25 search; fall back transparently to SQL lexical matching if missing."""
    fts_expr = _fts_query_expression(query)
    tokens = [tok for tok in re.findall(r"[a-zA-Z0-9_]{2,}", query.lower())]
    if not fts_expr:
        return [], db._table_exists(conn, "source_chunks_fts")

    clauses = ["sd.ingestion_status IN ('indexed', 'partial')"]
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("sd.subject = ?")
        params.append(subject.strip())
    if document_ids:
        placeholders = ",".join("?" for _ in document_ids)
        clauses.append(f"sd.document_id IN ({placeholders})")
        params.extend(int(d) for d in document_ids)

    where_extra = " AND ".join(clauses)

    if db._table_exists(conn, "source_chunks_fts"):
        try:
            rows = conn.execute(
                f"""
                SELECT sc.chunk_id, bm25(source_chunks_fts) AS rank_score
                FROM source_chunks_fts
                INNER JOIN source_chunks AS sc ON sc.chunk_id = source_chunks_fts.rowid
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE source_chunks_fts MATCH ? AND {where_extra}
                ORDER BY rank_score ASC
                LIMIT ?
                """,
                (fts_expr, *params, int(limit)),
            ).fetchall()
            # SQLite bm25() returns negative scores (smaller/more negative = better match).
            ranked = [(int(r["chunk_id"]), round(max(0.001, -float(r["rank_score"])), 4)) for r in rows]
            return ranked, True
        except sqlite3.Error:
            pass

    # Parameterized lexical token-overlap fallback when FTS5 is disabled/unavailable.
    rows = conn.execute(
        f"""
        SELECT sc.chunk_id, sc.content, sc.section_title
        FROM source_chunks AS sc
        INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
        WHERE {where_extra}
        """,
        tuple(params),
    ).fetchall()
    q_set = set(tokens)
    scored: list[tuple[int, float]] = []
    for r in rows:
        body_words = set(re.findall(r"[a-zA-Z0-9_]{2,}", f"{r['section_title'] or ''} {r['content']}".lower()))
        hits = len(q_set & body_words)
        if hits > 0:
            scored.append((int(r["chunk_id"]), round(hits / max(1, len(q_set)), 4)))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:limit], False


def retrieve_chunks(
    query: str,
    *,
    subject: str | None = None,
    document_ids: Sequence[int] | None = None,
    top_k: int = 6,
    force_offline: bool = False,
    embedding_client: Any | None = None,
    db_path: str | Path | None = None,
) -> RetrievalOutcome:
    """Retrieve grounded chunks combining SQLite FTS5 + same-space Vector Search via RRF."""
    db.init_course_brain_db(db_path)
    clean_q = " ".join(query.strip().split())
    k_limit = max(1, min(int(top_k), 25))

    provider = get_active_embedding_provider(force_offline=force_offline, client=embedding_client)
    space = provider.space()
    store = SQLiteVectorStore(db_path=db_path)

    with db.get_conn(db_path) as conn:
        kw_ranked, fts_used = _keyword_search_fts5(
            conn,
            clean_q,
            subject=subject,
            document_ids=document_ids,
            limit=max(20, k_limit * 3),
        )

    vec_ranked: list[tuple[int, float]] = []
    compat_count = 0
    incompat_count = 0
    warning = ""

    if clean_q:
        try:
            q_mat = provider.embed_texts([clean_q])
            actual_space = EmbeddingSpace(
                provider=space.provider,
                model=space.model,
                dimensions=int(q_mat.shape[1]),
                vector_kind=space.vector_kind,
            )
            space = actual_space
            vec_res = store.search(
                q_mat[0],
                actual_space,
                top_k=max(20, k_limit * 3),
                subject=subject,
                document_ids=document_ids,
            )
            compat_count = int(vec_res["compatible_count"])
            incompat_count = int(vec_res["incompatible_count"])
            vec_ranked = sorted(vec_res["scores"].items(), key=lambda kv: kv[1], reverse=True)
        except Exception as exc:
            warning = f"Vector search skipped ({exc}); using keyword retrieval only."

    if incompat_count > 0 and compat_count == 0:
        warning = (
            f"Found {incompat_count} chunk embedding(s) built with another model/dimension; "
            "click 'Re-index Embeddings' to enable vector matching under the current model."
        )
    elif incompat_count > 0:
        warning = f"Skipped {incompat_count} vector(s) from incompatible embedding model/dimensions."

    kw_score_map = {cid: sc for cid, sc in kw_ranked}
    vec_score_map = {cid: sc for cid, sc in vec_ranked}
    kw_rank_map = {cid: idx for idx, (cid, _sc) in enumerate(kw_ranked, start=1)}
    vec_rank_map = {cid: idx for idx, (cid, _sc) in enumerate(vec_ranked, start=1)}

    all_cids = list(dict.fromkeys([cid for cid, _ in kw_ranked] + [cid for cid, _ in vec_ranked]))
    rrf_k = 60.0
    fused: list[tuple[int, float]] = []
    for cid in all_cids:
        score = 0.0
        if cid in kw_rank_map:
            score += 1.0 / (rrf_k + kw_rank_map[cid])
        if cid in vec_rank_map:
            score += 1.0 / (rrf_k + vec_rank_map[cid])
        fused.append((cid, round(score, 6)))
    fused.sort(key=lambda pair: pair[1], reverse=True)
    top_cids = [cid for cid, _ in fused[:k_limit]]
    fusion_map = dict(fused)

    if space.vector_kind == "dense_neural" and compat_count > 0:
        mode_label = (
            "HYBRID NEURAL + FTS5"
            if fts_used
            else "HYBRID NEURAL + LEXICAL FALLBACK"
        )
    else:
        mode_label = (
            "OFFLINE LEXICAL (FTS5 + Hashed TF-IDF)"
            if fts_used
            else "OFFLINE LEXICAL (SQL Fallback + Hashed TF-IDF)"
        )

    hits: list[RetrievalChunkHit] = []
    if top_cids:
        placeholders = ",".join("?" for _ in top_cids)
        with db.get_conn(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    sc.chunk_id,
                    sc.document_id,
                    sc.page_number,
                    sc.section_title,
                    sc.source_locator,
                    sc.content,
                    sd.original_filename,
                    sd.subject
                FROM source_chunks AS sc
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE sc.chunk_id IN ({placeholders})
                """,
                tuple(top_cids),
            ).fetchall()
        row_map = {int(r["chunk_id"]): dict(r) for r in rows}
        for cid in top_cids:
            row = row_map.get(cid)
            if not row:
                continue
            full_text = str(row["content"])
            snippet = full_text[:280].replace("\n", " ").strip() + ("..." if len(full_text) > 280 else "")
            hits.append(
                RetrievalChunkHit(
                    chunk_id=cid,
                    document_id=int(row["document_id"]),
                    original_filename=str(row["original_filename"]),
                    subject=str(row["subject"]),
                    source_locator=str(row["source_locator"]),
                    page_number=row["page_number"],
                    section_title=row["section_title"],
                    snippet=snippet,
                    content=full_text,
                    retrieval_mode=mode_label,
                    keyword_score=round(float(kw_score_map.get(cid, 0.0)), 4),
                    vector_score=round(float(vec_score_map.get(cid, 0.0)), 4),
                    fusion_score=round(float(fusion_map.get(cid, 0.0)), 6),
                )
            )

    return RetrievalOutcome(
        query=clean_q,
        retrieval_mode=mode_label,
        fts_used=fts_used,
        vector_mode=space.vector_kind,
        embedding_space_label=space.label(),
        compatible_vector_count=compat_count,
        incompatible_vector_count=incompat_count,
        warning=warning,
        hits=hits,
    )
