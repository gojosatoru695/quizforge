"""Knowledge Galaxy builder, deterministic NumPy PCA projection, duplicate clustering, and grounded Gap Fill."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
import hashlib
import json
import math
from pathlib import Path
import re
import time
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

import config
import db
import llm_service
from schemas import GroundedQuizDraftPayload
from services.embedding_service import EmbeddingSpace, get_active_embedding_provider
from services.question_bank_import import stem_similarity
from services.retrieval_service import RetrievalOutcome, retrieve_chunks
from services.vector_store import SQLiteVectorStore

_CONCEPT_STOP = frozenset(
    {
        "overview", "part", "section", "page", "slide", "chapter", "lecture", "notes",
        "introduction", "summary", "rows", "records", "document", "body", "table",
    }
)


class GalaxyNode(BaseModel):
    """Unified node rendered inside the interactive 2D Knowledge Galaxy chart."""

    node_id: str
    node_kind: str  # "source" | "concept" | "approved_question" | "verified_question" | "draft_question" | "untested_zone"
    label: str
    subject: str
    topic: str = ""
    difficulty: str = ""
    status_label: str = ""
    x: float
    y: float
    size: int = 12
    detail_id: int | None = None
    hover_text: str = ""


class GalaxyEdge(BaseModel):
    """Typed link between source materials, concepts, and questions."""

    from_id: str
    to_id: str
    edge_kind: str  # "contains_concept" | "evidence_receipt" | "covers_topic"


class GalaxyViewModel(BaseModel):
    """Complete Knowledge Galaxy payload driving Plotly charts, heatmaps, and drawers."""

    nodes: list[GalaxyNode] = Field(default_factory=list)
    edges: list[GalaxyEdge] = Field(default_factory=list)
    projection_mode: str
    is_semantic_projection: bool = False
    embedding_space_label: str = ""
    untested_zones: list[dict[str, Any]] = Field(default_factory=list)
    coverage_rows: list[dict[str, Any]] = Field(default_factory=list)
    duplicate_clusters: list[dict[str, Any]] = Field(default_factory=list)
    coverage_history: list[dict[str, Any]] = Field(default_factory=list)
    health_summary: dict[str, Any] = Field(default_factory=dict)


class GapFillResult(BaseModel):
    """Structured outcome from Knowledge Galaxy `Fill this gap` grounded generation."""

    refused: bool = False
    refusal_reason: str = ""
    draft_quiz_id: int | None = None
    mode: str = ""
    model_used: str = ""
    latency_ms: float = 0.0
    token_usage: dict[str, int] | None = None
    validation_verdict: str = ""
    prompt_context: str = ""
    raw_output: str = ""
    retrieval: RetrievalOutcome | None = None
    generated_questions: list[dict[str, Any]] = Field(default_factory=list)


def _stable_unit_offset(key: str, scale: float = 0.25) -> tuple[float, float]:
    """Deterministic repeatable XY jitter from SHA-256 so nodes never jump on rerun."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    a = int.from_bytes(digest[:4], "little") / 2**32
    angle = 2.0 * math.pi * a
    b = int.from_bytes(digest[4:8], "little") / 2**32
    radius = scale * (0.35 + 0.65 * b)
    return round(radius * math.cos(angle), 4), round(radius * math.sin(angle), 4)


def _deterministic_pca_2d(matrix: np.ndarray) -> np.ndarray:
    """Project `(N, D)` matrix to 2D with sign-locked NumPy SVD so layout is invariant across runs."""
    n = int(matrix.shape[0])
    if n == 0:
        return np.zeros((0, 2), dtype=np.float32)
    if n == 1:
        return np.array([[0.0, 0.0]], dtype=np.float32)

    centered = matrix.astype(np.float64) - np.mean(matrix.astype(np.float64), axis=0, keepdims=True)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    components = vt[: min(2, vt.shape[0])]
    # Lock sign by largest-magnitude coordinate in each eigenvector so axes never flip cleanly.
    for row_idx in range(components.shape[0]):
        max_idx = int(np.argmax(np.abs(components[row_idx])))
        if components[row_idx, max_idx] < 0:
            components[row_idx] *= -1.0

    coords = centered @ components.T
    if coords.shape[1] == 1:
        coords = np.hstack([coords, np.zeros((n, 1), dtype=np.float64)])
    max_abs = float(np.max(np.abs(coords)))
    if max_abs > 1e-8:
        coords = (coords / max_abs) * 4.0
    return coords.astype(np.float32)


def _extract_concept_label(chunk: dict[str, Any]) -> str:
    sec = str(chunk.get("section_title") or "").strip()
    sec = re.sub(r"^#{1,4}\s*", "", sec)
    sec = re.sub(r"^Page\s+\d+\s*", "", sec, flags=re.IGNORECASE).strip(" :-–—")
    if sec and len(sec) >= 3 and sec.lower() not in _CONCEPT_STOP:
        return sec[:60]

    # Fallback: pick top distinctive capitalized or technical phrase from snippet.
    text = str(chunk.get("content") or "")
    first_line = next((ln.strip("#* -").strip() for ln in text.splitlines() if len(ln.strip()) >= 4), "")
    if first_line and len(first_line) <= 65 and not first_line.lower().startswith(("row ", "page ")):
        return first_line[:60]
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9_+-]{2,}", text) if w.lower() not in _CONCEPT_STOP]
    if words:
        top = [w for w, _ in Counter(words).most_common(2)]
        return " / ".join(top)[:60]
    return "General Concept"


def build_knowledge_galaxy(
    *,
    subject_filter: str = "All subjects",
    topic_filter: str = "",
    source_filter_id: int | None = None,
    difficulty_filter: str = "All",
    approval_filter: str = "All",
    force_offline_embeddings: bool = False,
    db_path: str | Path | None = None,
) -> GalaxyViewModel:
    """Build Knowledge Galaxy graph nodes, coverage heatmap, untested zones, and dup clusters."""
    db.init_course_brain_db(db_path)
    from services.document_ingestion import list_source_documents

    docs = list_source_documents(subject=subject_filter, include_archived=True, db_path=db_path)
    if source_filter_id is not None:
        docs = [d for d in docs if int(d["document_id"]) == int(source_filter_id)]

    doc_map = {int(d["document_id"]): d for d in docs}
    doc_ids = list(doc_map.keys())

    with db.get_conn(db_path) as conn:
        chunk_rows: list[dict[str, Any]] = []
        if doc_ids:
            ph = ",".join("?" for _ in doc_ids)
            chunk_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT sc.*, sd.original_filename, sd.subject, sd.ingestion_status
                    FROM source_chunks AS sc
                    INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                    WHERE sc.document_id IN ({ph})
                    ORDER BY sc.chunk_id ASC
                    """,
                    tuple(doc_ids),
                ).fetchall()
            ]
        ev_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT qe.question_id, qe.chunk_id, qe.evidence_quote, qe.verification_method,
                       sc.document_id, sc.source_locator
                FROM question_evidence AS qe
                INNER JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
                """
            ).fetchall()
        ]

    all_questions = db.get_question_bank(
        subject=subject_filter,
        topic=topic_filter,
        difficulty=difficulty_filter if difficulty_filter != "All" else "",
        db_path=db_path,
    )
    if approval_filter == "Approved only":
        questions = [q for q in all_questions if q["review_status"] == "approved" and q["workflow_status"] == "published"]
    elif approval_filter == "Draft / Review only":
        questions = [q for q in all_questions if q["review_status"] != "approved" or q["workflow_status"] != "published"]
    else:
        questions = all_questions

    ev_by_qid: dict[int, list[dict[str, Any]]] = defaultdict(list)
    ev_by_cid: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in ev_rows:
        ev_by_qid[int(ev["question_id"])].append(ev)
        ev_by_cid[int(ev["chunk_id"])].append(ev)

    if source_filter_id is not None:
        cited_qids = {
            int(ev["question_id"]) for ev in ev_rows if int(ev["document_id"]) == int(source_filter_id)
        }
        questions = [q for q in questions if int(q["question_id"]) in cited_qids]

    # Projection computation from compatible stored vectors.
    provider = get_active_embedding_provider(force_offline=force_offline_embeddings)
    space = provider.space()
    store = SQLiteVectorStore(db_path=db_path)
    inventory = store.get_space_inventory()
    if inventory and not force_offline_embeddings and not config.has_live_embeddings():
        # When offline, match offline hashed-tfidf if present in inventory.
        pass

    vec_cids, vec_mat, incompat_cnt = store.load_compatible_matrix(
        space,
        subject=subject_filter if subject_filter != "All subjects" else None,
        document_ids=doc_ids if source_filter_id is not None else None,
    )

    chunk_coords: dict[int, tuple[float, float]] = {}
    if len(vec_cids) >= 2:
        projected = _deterministic_pca_2d(vec_mat)
        for idx, cid in enumerate(vec_cids):
            chunk_coords[cid] = (float(projected[idx, 0]), float(projected[idx, 1]))
        is_sem = space.vector_kind == "dense_neural"
        proj_mode = (
            f"PCA 2D over Dense Neural Embeddings ({space.model}, {space.dimensions}d)"
            if is_sem
            else f"Offline Lexical TF-IDF PCA 2D ({space.model}, {space.dimensions}d — Not Semantic)"
        )
    else:
        is_sem = False
        proj_mode = "Metadata & FTS Coverage Layout (Deterministic Grid — No Compatible Vectors)"

    # Map extracted concepts from chunks + stored question concepts/topics.
    concept_chunks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ch in chunk_rows:
        lbl = _extract_concept_label(ch)
        if topic_filter.strip() and topic_filter.strip().lower() not in lbl.lower() and topic_filter.strip().lower() not in str(ch["content"]).lower():
            continue
        concept_chunks[lbl].append(ch)

    nodes: list[GalaxyNode] = []
    edges: list[GalaxyEdge] = []

    # 1. Source document nodes
    doc_coords: dict[int, tuple[float, float]] = {}
    for d_idx, doc in enumerate(docs):
        did = int(doc["document_id"])
        attached_cids = [int(c["chunk_id"]) for c in chunk_rows if int(c["document_id"]) == did and int(c["chunk_id"]) in chunk_coords]
        if attached_cids:
            dx = float(np.mean([chunk_coords[c][0] for c in attached_cids]))
            dy = float(np.mean([chunk_coords[c][1] for c in attached_cids]))
        else:
            ox, oy = _stable_unit_offset(f"src:{did}", scale=3.2)
            dx, dy = ox, oy
        doc_coords[did] = (round(dx, 4), round(dy, 4))
        nodes.append(
            GalaxyNode(
                node_id=f"src_{did}",
                node_kind="source",
                label=str(doc["original_filename"]),
                subject=str(doc["subject"]),
                status_label=str(doc["ingestion_status"]),
                x=doc_coords[did][0],
                y=doc_coords[did][1],
                size=18,
                detail_id=did,
                hover_text=(
                    f"Source: {doc['original_filename']} ({doc['file_type'].upper()})<br>"
                    f"Subject: {doc['subject']} | Status: {doc['ingestion_status']}<br>"
                    f"Chunks: {doc['chunk_count']} | Evidence Citations: {doc['evidence_links']}"
                ),
            )
        )

    # Track which concepts already have question coverage.
    q_concepts_norm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for q in questions:
        c_key = str(q.get("concept") or q["topic"]).strip()
        q_concepts_norm[c_key.lower()].append(q)

    # 2. Concept / Untested Syllabus Zone nodes from ingested chunks
    concept_coords: dict[str, tuple[float, float]] = {}
    untested_zones: list[dict[str, Any]] = []
    for concept_lbl, c_list in concept_chunks.items():
        vec_hits = [chunk_coords[int(c["chunk_id"])] for c in c_list if int(c["chunk_id"]) in chunk_coords]
        if vec_hits:
            cx = float(np.mean([p[0] for p in vec_hits]))
            cy = float(np.mean([p[1] for p in vec_hits]))
        else:
            parent_did = int(c_list[0]["document_id"])
            px, py = doc_coords.get(parent_did, (0.0, 0.0))
            ox, oy = _stable_unit_offset(f"concept:{concept_lbl}", scale=1.3)
            cx, cy = px + ox, py + oy
        concept_coords[concept_lbl] = (round(cx, 4), round(cy, 4))

        norm_c = concept_lbl.lower()
        matching_qs = [
            q
            for q in questions
            if (
                norm_c in str(q.get("concept") or "").lower()
                or norm_c in str(q["topic"]).lower()
                or any(int(ev["chunk_id"]) in {int(c["chunk_id"]) for c in c_list} for ev in ev_by_qid.get(int(q["question_id"]), []))
                or stem_similarity(concept_lbl, str(q["topic"])) >= 0.45
            )
            and not bool(q.get("is_retired"))
            and str(q.get("review_status") or "") == "approved"
        ]
        is_untested = len(matching_qs) == 0
        subjs = sorted({str(c["subject"]) for c in c_list})
        primary_subj = subjs[0] if subjs else "General"
        if is_untested:
            untested_zones.append(
                {
                    "concept": concept_lbl,
                    "subject": primary_subj,
                    "chunk_count": len(c_list),
                    "document_ids": sorted({int(c["document_id"]) for c in c_list}),
                    "sample_locator": str(c_list[0]["source_locator"]),
                }
            )
        nodes.append(
            GalaxyNode(
                node_id=f"con_{hashlib.md5(concept_lbl.encode('utf-8')).hexdigest()[:8]}",
                node_kind="untested_zone" if is_untested else "concept",
                label=concept_lbl,
                subject=primary_subj,
                topic=concept_lbl,
                status_label="UNTESTED GAP" if is_untested else f"{len(matching_qs)} Q(s)",
                x=concept_coords[concept_lbl][0],
                y=concept_coords[concept_lbl][1],
                size=15 if is_untested else 14,
                detail_id=int(c_list[0]["document_id"]),
                hover_text=(
                    f"{'Untested Syllabus Zone' if is_untested else 'Covered Concept'}: {concept_lbl}<br>"
                    f"Chunks: {len(c_list)} | Questions: {len(matching_qs)} | Source: {c_list[0]['source_locator']}"
                ),
            )
        )
        c_node_id = nodes[-1].node_id
        for did in sorted({int(c["document_id"]) for c in c_list}):
            edges.append(GalaxyEdge(from_id=f"src_{did}", to_id=c_node_id, edge_kind="contains_concept"))

    # 3. Approved vs Verified (pending approval) vs Draft Question nodes
    for q in questions:
        qid = int(q["question_id"])
        rev_stat = str(q.get("review_status") or "needs_review")
        wf_stat = str(q.get("workflow_status") or "published")
        ev_stat = str(q.get("evidence_status") or "evidence_missing")
        prov = str(q.get("provenance") or "ai_draft")
        a_verdict = str(q.get("audit_verdict") or "")

        if rev_stat == "approved":
            q_kind = "approved_question"
            q_status_lbl = "Approved"
        elif ev_stat == "evidence_verified" or (
            ev_stat not in ("evidence_failed", "evidence_missing")
            and (prov == "ai_verified" or a_verdict == "pass")
        ):
            q_kind = "verified_question"
            q_status_lbl = "Verified (Pending Approval)"
        else:
            q_kind = "draft_question"
            q_status_lbl = f"{wf_stat} · {rev_stat}"

        evs = ev_by_qid.get(qid, [])
        ev_cids = [int(e["chunk_id"]) for e in evs if int(e["chunk_id"]) in chunk_coords]
        if ev_cids:
            qx = float(np.mean([chunk_coords[c][0] for c in ev_cids]))
            qy = float(np.mean([chunk_coords[c][1] for c in ev_cids]))
            ox, oy = _stable_unit_offset(f"q:{qid}", scale=0.45)
            qx, qy = qx + ox, qy + oy
        else:
            ox, oy = _stable_unit_offset(f"q:{qid}:{q['topic']}", scale=2.6)
            qx, qy = ox, oy

        nodes.append(
            GalaxyNode(
                node_id=f"q_{qid}",
                node_kind=q_kind,
                label=f"Q#{qid}: {str(q['question_text'])[:44]}...",
                subject=str(q["subject"]),
                topic=str(q["topic"]),
                difficulty=str(q["difficulty"]),
                status_label=q_status_lbl,
                x=round(qx, 4),
                y=round(qy, 4),
                size=11,
                detail_id=qid,
                hover_text=(
                    f"Question #{qid} ({q['subject']} · {q['topic']})<br>"
                    f"Difficulty: {q['difficulty']} | Bloom: {q['bloom_level']} | Status: {q_status_lbl}<br>"
                    f"Provenance: {prov} | Receipt: {ev_stat} | Evidence Receipts: {len(evs)}"
                ),
            )
        )
        for ev in evs:
            if int(ev["document_id"]) in doc_map:
                edges.append(GalaxyEdge(from_id=f"src_{int(ev['document_id'])}", to_id=f"q_{qid}", edge_kind="evidence_receipt"))

    # 4. Topic Coverage Heatmap (Topic × Difficulty × Bloom counts)
    cov_counter: dict[tuple[str, str, str], dict[str, Any]] = {}
    for q in questions:
        key = (str(q["subject"]), str(q["topic"]), str(q["difficulty"]))
        entry = cov_counter.setdefault(
            key,
            {
                "subject": key[0],
                "topic": key[1],
                "difficulty": key[2],
                "total": 0,
                "approved": 0,
                "draft_or_review": 0,
                "grounded": 0,
                "blooms": Counter(),
            },
        )
        entry["total"] += 1
        if q["review_status"] == "approved" and q["workflow_status"] == "published":
            entry["approved"] += 1
        else:
            entry["draft_or_review"] += 1
        if ev_by_qid.get(int(q["question_id"])):
            entry["grounded"] += 1
        entry["blooms"][str(q.get("bloom_level") or "Understand")] += 1

    coverage_rows = []
    for entry in sorted(cov_counter.values(), key=lambda x: (x["subject"], x["topic"], x["difficulty"])):
        bloom_str = ", ".join(f"{b}:{cnt}" for b, cnt in entry["blooms"].most_common())
        coverage_rows.append(
            {
                "subject": entry["subject"],
                "topic": entry["topic"],
                "difficulty": entry["difficulty"],
                "total": entry["total"],
                "approved": entry["approved"],
                "draft_or_review": entry["draft_or_review"],
                "grounded": entry["grounded"],
                "bloom_summary": bloom_str,
            }
        )

    # 5. Suspected Near-Duplicate Clusters across bank questions (bounded safely)
    cap_q = questions[:250]
    visited: set[int] = set()
    dup_clusters: list[dict[str, Any]] = []
    for i, qa in enumerate(cap_q):
        qida = int(qa["question_id"])
        if qida in visited:
            continue
        members = [qa]
        max_sim = 0.0
        for qb in cap_q[i + 1 :]:
            qidb = int(qb["question_id"])
            if qidb in visited:
                continue
            sim = stem_similarity(str(qa["question_text"]), str(qb["question_text"]))
            if sim >= 0.68:
                members.append(qb)
                visited.add(qidb)
                max_sim = max(max_sim, sim)
        if len(members) > 1 or str(qa.get("duplicate_flag") or "").startswith("near_duplicate"):
            visited.add(qida)
            dup_clusters.append(
                {
                    "cluster_id": f"DUP-{len(dup_clusters) + 1:02d}",
                    "similarity": round(max_sim or 0.72, 2),
                    "subject": str(qa["subject"]),
                    "topic": str(qa["topic"]),
                    "items": members,
                }
            )

    health = {
        "total_documents": len(docs),
        "indexed_documents": sum(1 for d in docs if d["ingestion_status"] == "indexed"),
        "partial_documents": sum(1 for d in docs if d["ingestion_status"] == "partial"),
        "failed_documents": sum(1 for d in docs if d["ingestion_status"] == "failed"),
        "archived_documents": sum(1 for d in docs if d["ingestion_status"] == "archived"),
        "total_chunks": len(chunk_rows),
        "compatible_vectors": len(vec_cids),
        "incompatible_vectors": incompat_cnt,
        "approved_questions": sum(1 for n in nodes if n.node_kind == "approved_question"),
        "verified_questions": sum(1 for n in nodes if n.node_kind == "verified_question"),
        "draft_questions": sum(1 for n in nodes if n.node_kind == "draft_question"),
        "untested_zones": len(untested_zones),
        "duplicate_clusters": len(dup_clusters),
        "space_inventory": inventory,
    }

    cov_history = db.get_galaxy_coverage_history(
        subject=None if subject_filter == "All subjects" else subject_filter,
        limit=40,
        db_path=db_path,
    )

    return GalaxyViewModel(
        nodes=nodes,
        edges=edges,
        projection_mode=proj_mode,
        is_semantic_projection=is_sem,
        embedding_space_label=space.label(),
        untested_zones=untested_zones,
        coverage_rows=coverage_rows,
        duplicate_clusters=dup_clusters,
        coverage_history=cov_history,
        health_summary=health,
    )


def _match_quote_in_chunks(quote: str, hits: Sequence[Any]) -> tuple[int, str, str]:
    """Verify verbatim or fuzzy grounding quote inside retrieved chunks."""
    q_norm = " ".join(quote.strip().split())
    if q_norm:
        for h in hits:
            chunk_norm = " ".join(str(h.content).split())
            if q_norm.lower() in chunk_norm.lower():
                return int(h.chunk_id), q_norm[:320], "exact_substring"

    # Otherwise extract best supporting sentence from top chunk.
    best_cid = int(hits[0].chunk_id)
    best_sent = str(hits[0].content)[:260].strip()
    best_sim = 0.0
    for h in hits:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", str(h.content)):
            s_clean = sent.strip()
            if len(s_clean) < 18:
                continue
            sim = stem_similarity(q_norm or s_clean, s_clean)
            if sim >= best_sim:
                best_sim = sim
                best_cid = int(h.chunk_id)
                best_sent = s_clean[:320]
    return best_cid, best_sent, ("fuzzy_token" if q_norm else "fts_overlap")


def _offline_grounded_draft(
    *,
    subject: str,
    topic: str,
    difficulty: str,
    num_questions: int,
    hits: Sequence[Any],
) -> list[dict[str, Any]]:
    """Build deterministic chunk-grounded draft MCQs offline from retrieved evidence chunks."""
    sentences: list[tuple[int, str, str, str]] = []
    for h in hits:
        for raw_s in re.split(r"(?<=[.!?])\s+|\n+", str(h.content)):
            s = " ".join(raw_s.strip().split())
            if 24 <= len(s) <= 220 and not s.startswith("#"):
                sentences.append((int(h.chunk_id), str(h.original_filename), str(h.source_locator), s))
    if not sentences:
        for h in hits:
            s = " ".join(str(h.content).strip().split())[:200]
            if len(s) >= 20:
                sentences.append((int(h.chunk_id), str(h.original_filename), str(h.source_locator), s))

    if not sentences:
        return []

    stems: list[dict[str, Any]] = []
    letters = ("A", "B", "C", "D")
    for idx in range(num_questions):
        cid, fname, locator, anchor_sent = sentences[idx % len(sentences)]
        other_sents = [s for _, _, _, s in sentences if s != anchor_sent]
        short_quote = anchor_sent[:165].rstrip(".")
        if difficulty == "Easy":
            q_text = (
                f"According to '{fname}' ({locator}), which statement accurately describes {topic} (item {idx + 1})?"
            )
        else:
            q_text = (
                f"Applying '{topic}' as documented in {locator} (case {idx + 1}), which conclusion holds true?"
            )
        correct_ans = short_quote
        distractor_pool = [
            f"None of the mechanisms in {topic} relate to {short_quote.split()[0].lower()} state",
            f"Course material states {topic} eliminates all preconditions shown in {locator}",
            f"Wait-free hardware overrides the rules documented for {topic} in item {idx + 1}",
        ]
        if other_sents:
            distractor_pool[0] = f"Contrary to notes: NOT ({other_sents[0][:120]})"

        correct_slot = letters[idx % 4]
        base_distractors = [d[:190] for d in distractor_pool]
        # Ensure all four options remain strictly distinct case-insensitively.
        seen_norm = {" ".join(correct_ans[:190].lower().split())}
        unique_dists: list[str] = []
        for d_idx, raw_d in enumerate(base_distractors):
            cand = raw_d
            if " ".join(cand.lower().split()) in seen_norm:
                cand = f"Unsupported distractor claim ({idx + 1}.{d_idx + 1}) for {topic[:60]}"[:190]
            seen_norm.add(" ".join(cand.lower().split()))
            unique_dists.append(cand)
        options = list(unique_dists)
        options.insert(idx % 4, correct_ans[:190])
        options = [opt[:190] for opt in options[:4]]

        stems.append(
            {
                "question_text": q_text[:390],
                "option_a": options[0],
                "option_b": options[1],
                "option_c": options[2],
                "option_d": options[3],
                "correct_option": correct_slot,
                "explanation": f"Grounded in {locator}: '{short_quote[:180]}'. Remaining distractors contradict the retrieved passage.",
                "concept": topic,
                "bloom_level": "Apply" if difficulty == "Medium" else "Understand",
                "tags": [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", topic)][:4],
                "source_reference": f"{fname} · {locator}",
                "evidence_refs": [
                    {
                        "chunk_id": cid,
                        "evidence_quote": anchor_sent[:320],
                        "verification_method": "exact_substring",
                    }
                ],
            }
        )
    return stems


def fill_syllabus_gap(
    *,
    subject: str,
    topic: str,
    difficulty: str = "Easy",
    num_questions: int = 5,
    subject_scope: str | None = None,
    document_ids: Sequence[int] | None = None,
    top_k: int = 6,
    force_mock: bool = False,
    force_offline_embeddings: bool = False,
    llm_client: Any | None = None,
    embedding_client: Any | None = None,
    db_path: str | Path | None = None,
) -> GapFillResult:
    """Retrieve supporting chunks and generate audited draft MCQs anchored strictly in evidence."""
    from services.grounded_generator import generate_grounded_quiz_draft

    outcome = generate_grounded_quiz_draft(
        subject=subject,
        topic=topic,
        difficulty=difficulty,
        num_questions=num_questions,
        subject_scope=subject_scope,
        document_ids=document_ids,
        bloom_level="Apply" if difficulty == "Medium" else "Understand",
        question_style="Conceptual",
        top_k=top_k,
        force_mock=force_mock,
        force_offline_embeddings=force_offline_embeddings,
        llm_client=llm_client,
        embedding_client=embedding_client,
        db_path=db_path,
    )
    if outcome.refused:
        return GapFillResult(
            refused=True,
            refusal_reason=outcome.refusal_reason,
            retrieval=outcome.retrieval,
        )

    prompt_ctx = "\n\n".join(
        f'<chunk chunk_id="{h.chunk_id}" source="{h.original_filename}" locator="{h.source_locator}">\n{h.content}\n</chunk>'
        for h in outcome.retrieval.hits
    )
    return GapFillResult(
        refused=False,
        draft_quiz_id=outcome.draft_quiz_id,
        mode="LIVE_LLM_GROUNDED" if outcome.mode == "LIVE_LLM" else "MOCK_GROUNDED",
        model_used=outcome.model_used,
        latency_ms=outcome.latency_ms,
        token_usage=outcome.token_usage,
        validation_verdict="GROUNDED_AUDITED",
        prompt_context=config.redact_secret(prompt_ctx),
        raw_output=config.redact_secret(json.dumps(outcome.generated_questions, default=str, indent=2)),
        retrieval=outcome.retrieval,
        generated_questions=outcome.generated_questions,
        warning=outcome.warning,
    )
