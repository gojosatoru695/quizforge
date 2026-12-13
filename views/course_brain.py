"""Faculty Course Brain & Knowledge Galaxy workspace (`Course Materials`, `Question Bank Import`, `Knowledge Galaxy`, `Retrieval Inspector`)."""

from __future__ import annotations

import html
import json
import sqlite3
from typing import Any

import plotly.graph_objects as go
from pydantic import ValidationError
import streamlit as st

import config
import db
from llm_service import QuizGenerationError
from services.document_ingestion import (
    SUPPORTED_EXTENSIONS,
    get_document_chunks,
    ingest_course_material,
    list_source_documents,
    parser_availability,
)
from services.embedding_service import get_active_embedding_provider
from services.knowledge_galaxy import (
    GapFillResult,
    build_knowledge_galaxy,
    fill_syllabus_gap,
)
from services.question_bank_import import (
    BankImportReport,
    build_sample_csv_template,
    build_sample_json_template,
    import_question_bank_file,
    propose_mcqs_from_pdf_document,
)
from services.retrieval_service import RetrievalOutcome, retrieve_chunks
from services.vector_store import SQLiteVectorStore
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_provenance_badge,
    render_question_card,
    render_receipt_badge,
    render_status_pill,
)

_SUB_VIEWS: tuple[str, ...] = (
    "Course Materials",
    "Question Bank Import",
    "Knowledge Galaxy",
    "Retrieval Inspector",
)


def _keep_sub_view() -> None:
    if st.session_state.get("course_brain_tab") is None:
        st.session_state["course_brain_tab"] = st.session_state.get(
            "_prev_course_brain_tab", "Course Materials"
        )
    else:
        st.session_state["_prev_course_brain_tab"] = st.session_state["course_brain_tab"]


def _switch_sub_view(target: str) -> None:
    if target in _SUB_VIEWS:
        st.session_state["course_brain_tab"] = target
        st.session_state["_prev_course_brain_tab"] = target


def _render_course_materials() -> None:
    """Section A: Course document upload, SHA-256 dedupe, chunk inspection, and safe archive/delete."""
    avail = parser_availability()
    max_mb = config.get_max_upload_mb()
    parser_pills = " ".join(
        render_status_pill(f"{ext.upper()} ✓" if ok else f"{ext.upper()} ✕", kind="valid" if ok else "warn")
        for ext, ok in avail.items()
    )

    with st.container(border=True):
        st.markdown("### Upload Course Materials")
        st.markdown(
            f'<div class="oa-pill-row" style="margin-bottom:8px;">{parser_pills}</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"Max file size: {max_mb} MB. Scanned image-only PDF pages report `no extractable text` (no OCR in this milestone). "
            "All extracted text is stored and passed cleanly as untrusted data inside delimiters."
        )

        uploaded = st.file_uploader(
            "Select Course Document",
            type=list(SUPPORTED_EXTENSIONS),
            key="cb_material_uploader",
        )
        c1, c2, c3, c4 = st.columns([1.3, 0.8, 0.8, 0.9], gap="medium", vertical_alignment="bottom")
        with c1:
            mat_subject = st.text_input(
                "Course Subject Label",
                value="Computer Science",
                key="cb_material_subject",
                placeholder="e.g., Operating Systems, Python Basics",
            )
        with c2:
            chunk_target = st.number_input(
                "Target Chunk Chars",
                min_value=300,
                max_value=2400,
                value=900,
                step=100,
                key="cb_chunk_target",
            )
        with c3:
            chunk_overlap = st.number_input(
                "Chunk Overlap",
                min_value=0,
                max_value=400,
                value=150,
                step=50,
                key="cb_chunk_overlap",
            )
        with c4:
            force_reindex = st.checkbox("Re-index if duplicate", value=False, key="cb_force_reindex")

        if st.button(
            "Ingest & Index Material",
            type="primary",
            key="cb_ingest_btn",
            width="stretch",
            disabled=(uploaded is None),
        ):
            if uploaded is None:
                st.warning("Choose a course material file above first.")
            else:
                try:
                    raw = uploaded.getvalue()
                    with st.spinner(f"Hashing, extracting & indexing '{uploaded.name}'..."):
                        rep = ingest_course_material(
                            filename=uploaded.name,
                            raw_bytes=raw,
                            subject=mat_subject or "General",
                            target_chars=int(chunk_target),
                            overlap_chars=int(chunk_overlap),
                            force_reindex=bool(force_reindex),
                            force_offline_embeddings=bool(st.session_state.get("cb_force_offline_emb", False)),
                        )
                    st.session_state["cb_last_ingestion"] = rep.model_dump()
                    st.rerun()
                except Exception as exc:
                    st.markdown(
                        render_alert("error", "Ingestion Failed", config.redact_secret(str(exc))),
                        unsafe_allow_html=True,
                    )

    last_ing = st.session_state.get("cb_last_ingestion")
    if last_ing:
        st_kind = (
            "valid"
            if last_ing["ingestion_status"] == "indexed"
            else ("warn" if last_ing["ingestion_status"] == "partial" else "error")
        )
        title = (
            "Already Indexed (SHA-256 Match)"
            if last_ing.get("already_indexed")
            else f"Ingestion Report · {last_ing['original_filename']}"
        )
        st.markdown(
            render_alert(st_kind, title, str(last_ing.get("message") or "")),
            unsafe_allow_html=True,
        )
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Status", str(last_ing["ingestion_status"]).upper(), accent=st_kind),
                    render_kpi_card("Pages / Units", str(last_ing["page_or_sheet_count"]), accent="indigo"),
                    render_kpi_card("Chunks Stored", str(last_ing["chunk_count"]), accent="mint"),
                    render_kpi_card("SHA-256", str(last_ing["content_sha256"])[:12] + "…", hint=str(last_ing.get("embedding_space") or "Stored"), accent="slate"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        if last_ing.get("skipped_areas"):
            st.warning("Skipped areas: " + " | ".join(last_ing["skipped_areas"][:6]))
        if last_ing.get("errors"):
            st.error("Extraction notes: " + " | ".join(last_ing["errors"]))

    st.divider()
    st.markdown("### Course Document Library")

    all_docs = list_source_documents(include_archived=True)
    if not all_docs:
        st.markdown(
            render_alert(
                "info",
                "No Course Materials Indexed Yet",
                "Upload PDF, DOCX, PPTX, Markdown, TXT, CSV, JSON, or XLSX materials above to populate Course Brain and Knowledge Galaxy.",
            ),
            unsafe_allow_html=True,
        )
        return

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.4, 1.0, 0.8, 0.8], gap="medium")
        with f1:
            d_search = st.text_input("Search Filename or Subject", key="cb_lib_search")
        with f2:
            subjs = ["All subjects"] + sorted({str(d["subject"]) for d in all_docs})
            d_subj = st.selectbox("Subject Filter", options=subjs, key="cb_lib_subj")
        with f3:
            d_type = st.selectbox("Format", options=["All"] + [e.upper() for e in SUPPORTED_EXTENSIONS], key="cb_lib_type")
        with f4:
            d_stat = st.selectbox("Status", options=["All", "indexed", "partial", "failed", "archived"], key="cb_lib_status")

    filtered_docs = list_source_documents(
        search=d_search,
        subject=d_subj,
        file_type="" if d_type == "All" else d_type.lower(),
        status=d_stat,
        include_archived=True,
    )
    if not filtered_docs:
        st.markdown(render_alert("info", "No Matching Documents", "Adjust filters above."), unsafe_allow_html=True)
        return

    for doc in filtered_docs:
        did = int(doc["document_id"])
        status_kind = (
            "valid"
            if doc["ingestion_status"] == "indexed"
            else ("warn" if doc["ingestion_status"] == "partial" else ("info" if doc["ingestion_status"] == "archived" else "error"))
        )
        with st.container(border=True):
            st.markdown(
                f'<div class="oa-pill-row" style="margin-bottom:6px;">'
                f"{render_status_pill(f'DOC #{did} · {doc['file_type'].upper()}', kind='live')} "
                f"{render_status_pill(str(doc['ingestion_status']).upper(), kind=status_kind)} "
                f"{render_status_pill(f'{doc['chunk_count']} Chunks', kind='info')} "
                f"{render_status_pill(f'{doc['evidence_links']} Question Receipt(s)', kind='mint' if doc['evidence_links'] else 'slate')}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"**`{doc['original_filename']}`** · Subject: `{doc['subject']}` · "
                f"SHA: `{str(doc['content_sha256'])[:12]}…` · Size: `{doc['file_size']} B` · Added `{doc['created_at_local']}`"
            )
            if doc.get("extraction_error"):
                st.caption(f"Extraction note: {doc['extraction_error']}")

            b1, b2, b3, b4 = st.columns([1.15, 1.25, 0.8, 0.8], gap="small")
            with b1:
                if st.button("Preview Chunks", key=f"cb_doc_prev_{did}", width="stretch"):
                    cur = st.session_state.get("cb_open_doc_id")
                    st.session_state["cb_open_doc_id"] = None if cur == did else did
            with b2:
                if st.button("Re-index Vectors", key=f"cb_doc_reidx_{did}", width="stretch"):
                    prov = get_active_embedding_provider(
                        force_offline=bool(st.session_state.get("cb_force_offline_emb", False))
                    )
                    res = SQLiteVectorStore().reindex_all_chunks(prov)
                    st.toast(f"Re-indexed {res['reindexed_chunks']} chunk(s) under {res['space']}.")
                    st.rerun()
            with b3:
                if st.button("Archive", key=f"cb_doc_arch_{did}", width="stretch", disabled=(doc["ingestion_status"] == "archived")):
                    db.archive_source_document(did)
                    st.toast(f"Archived '{doc['original_filename']}' safely (citations preserved).")
                    st.rerun()
            with b4:
                if st.button("Delete", key=f"cb_doc_del_{did}", width="stretch"):
                    ok, msg = db.delete_source_document(did)
                    if ok:
                        st.session_state.pop("cb_doc_delete_warn", None)
                        st.toast(msg)
                        st.rerun()
                    else:
                        st.session_state["cb_doc_delete_warn"] = {"document_id": did, "msg": msg}

            warn_state = st.session_state.get("cb_doc_delete_warn")
            if warn_state and int(warn_state["document_id"]) == did:
                st.markdown(render_alert("warn", "Evidence Integrity Guard (ON DELETE RESTRICT)", str(warn_state["msg"])), unsafe_allow_html=True)
                links = db.get_source_evidence_links(did)
                if links:
                    st.dataframe(
                        [
                            {
                                "question_id": ln["question_id"],
                                "workflow_status": ln["workflow_status"],
                                "source_locator": ln["source_locator"],
                                "question_text": str(ln["question_text"])[:90],
                            }
                            for ln in links
                        ],
                        width="stretch",
                        hide_index=True,
                    )
                if all(ln["workflow_status"] != "published" for ln in links) and links:
                    if st.button("Detach Draft-Only Evidence & Delete Source", key=f"cb_doc_detach_{did}"):
                        db.detach_draft_evidence_for_document(did)
                        db.delete_source_document(did)
                        st.session_state.pop("cb_doc_delete_warn", None)
                        st.rerun()

            if st.session_state.get("cb_open_doc_id") == did:
                chunks = get_document_chunks(did)
                st.caption(f"Extracted {len(chunks)} chunk(s):")
                for ch in chunks[:20]:
                    with st.expander(f"Chunk #{ch['chunk_id']} · {ch['source_locator']}", expanded=False):
                        st.caption(f"Embedding: {ch.get('emb_provider') or 'none'}:{ch.get('emb_model') or 'none'} ({ch.get('emb_dimensions') or 0}d · {ch.get('emb_kind') or 'none'})")
                        st.text(ch["content"])


def _render_bank_import() -> None:
    """Section B: CSV/XLSX/JSON Question Bank Import + optional Live-LLM PDF extraction."""
    with st.container(border=True):
        st.markdown("### Import Structured Question Bank (CSV, XLSX, JSON)")
        st.caption(
            "Each row validates independently through Pydantic v2 (`subject`, `topic`, `difficulty`, `question_text`, "
            "`option_a..d`, `correct_option`, `explanation`, optional `concept`, `bloom_level`, `tags`, `source_reference`). "
            "Accepted questions store inside a `quiz_workflow.status='bank'` container (never exposed to Student Portal)."
        )

        t1, t2 = st.columns(2, gap="medium")
        with t1:
            st.download_button(
                "Download Sample CSV Template",
                data=build_sample_csv_template(),
                file_name="quizforge_question_bank_template.csv",
                mime="text/csv",
                key="cb_dl_csv_tmpl",
                width="stretch",
            )
        with t2:
            st.download_button(
                "Download Sample JSON Template",
                data=build_sample_json_template(),
                file_name="quizforge_question_bank_template.json",
                mime="application/json",
                key="cb_dl_json_tmpl",
                width="stretch",
            )

        up_bank = st.file_uploader(
            "Upload Question Bank File",
            type=["csv", "xlsx", "json"],
            key="cb_bank_uploader",
        )
        d1, d2, d3, d4 = st.columns([1.2, 1.2, 0.8, 1.0], gap="medium")
        with d1:
            def_subj = st.text_input("Default Subject (if column empty)", value="", key="cb_bank_def_subj")
        with d2:
            def_top = st.text_input("Default Topic (if column empty)", value="", key="cb_bank_def_top")
        with d3:
            def_diff = st.selectbox("Default Difficulty", options=["Easy", "Medium"], key="cb_bank_def_diff")
        with d4:
            dup_thresh = st.slider("Near-Duplicate Threshold", min_value=0.55, max_value=0.95, value=0.72, step=0.05, key="cb_bank_dup_thresh")

        if st.button(
            "Validate & Import Question Bank",
            type="primary",
            key="cb_bank_import_btn",
            width="stretch",
            disabled=(up_bank is None),
        ):
            if up_bank is not None:
                try:
                    with st.spinner("Validating rows with Pydantic v2 & checking duplicates..."):
                        rep = import_question_bank_file(
                            filename=up_bank.name,
                            raw_bytes=up_bank.getvalue(),
                            default_subject=def_subj,
                            default_topic=def_top,
                            default_difficulty=def_diff,
                            near_duplicate_threshold=float(dup_thresh),
                        )
                    st.session_state["cb_last_bank_import"] = rep.model_dump()
                    st.rerun()
                except (ValueError, json.JSONDecodeError, UnicodeDecodeError, OSError, sqlite3.Error) as exc:
                    st.markdown(render_alert("error", "Import Failed", config.redact_secret(str(exc))), unsafe_allow_html=True)

    last_imp = st.session_state.get("cb_last_bank_import")
    if last_imp:
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Total Rows", str(last_imp["total_rows"]), accent="indigo"),
                    render_kpi_card("Accepted cleanly", str(last_imp["accepted_count"]), accent="mint"),
                    render_kpi_card("Near-Duplicates (Review)", str(last_imp["near_duplicate_count"]), accent="amber"),
                    render_kpi_card("Rejected / Exact Dupes", str(last_imp["rejected_count"] + last_imp["exact_duplicate_count"]), accent="rose"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        if last_imp["rows"]:
            st.dataframe(
                [
                    {
                        "row": r["row_number"],
                        "status": r["status"],
                        "subject": r["subject"],
                        "topic": r["topic"],
                        "question": r["question_preview"],
                        "note": r["duplicate_note"] or "; ".join(r["errors"]),
                    }
                    for r in last_imp["rows"]
                ],
                width="stretch",
                hide_index=True,
            )

    st.divider()
    with st.expander("Optional: Extract Candidate MCQs from Unstructured PDF (Live LLM Required)", expanded=False):
        pdf_docs = list_source_documents(file_type="pdf", include_archived=False)
        live_ready = config.has_live_llm()
        if not live_ready:
            st.markdown(
                render_alert(
                    "warn",
                    "Live LLM Not Configured",
                    "PDF MCQ proposal runs ONLY when `LLM_API_KEY` is configured in `.env`. Model proposals always start `needs_review` with exact source page excerpts shown.",
                ),
                unsafe_allow_html=True,
            )
        if not pdf_docs:
            st.caption("Upload and index a PDF in Course Materials first.")
        else:
            doc_choices = {int(d["document_id"]): f"#{d['document_id']} · {d['original_filename']} ({d['chunk_count']} chunks)" for d in pdf_docs}
            sel_pdf = st.selectbox("Select Indexed PDF", options=list(doc_choices.keys()), format_func=lambda k: doc_choices[k], key="cb_pdf_extract_doc")
            ex1, ex2 = st.columns(2, gap="medium")
            with ex1:
                pdf_subj = st.text_input("Target Subject", value=str(next((d["subject"] for d in pdf_docs if int(d["document_id"]) == int(sel_pdf)), "Computer Science")), key="cb_pdf_ext_subj")
            with ex2:
                pdf_top = st.text_input("Target Topic", value="Past Paper Extraction", key="cb_pdf_ext_top")

            if st.button(
                "Propose Candidate MCQs via Live LLM",
                key="cb_pdf_propose_btn",
                disabled=(not live_ready),
                width="stretch",
            ):
                try:
                    with st.spinner("Proposing structured MCQs from extracted PDF pages..."):
                        proposed, errs = propose_mcqs_from_pdf_document(
                            document_id=int(sel_pdf),
                            subject=pdf_subj,
                            topic=pdf_top,
                        )
                    st.session_state["cb_pdf_proposed"] = {"items": proposed, "errors": errs}
                except Exception as exc:
                    st.markdown(
                        render_alert("error", "PDF Extraction Error", config.redact_secret(str(exc))),
                        unsafe_allow_html=True,
                    )

            prop_state = st.session_state.get("cb_pdf_proposed")
            if prop_state:
                for idx, item in enumerate(prop_state.get("items", []), start=1):
                    st.markdown(
                        render_question_card(idx, len(prop_state["items"]), item, item["difficulty"], show_answer=True),
                        unsafe_allow_html=True,
                    )
                    st.caption(f"Unapproved AI Draft · Source: {item['source_reference']} · Excerpt: {item['source_excerpt']}")
                if prop_state.get("items") and st.button("Save Proposed Unapproved Items to Question Bank", key="cb_save_pdf_props_btn", type="primary"):
                    db.save_bank_import_container(
                        subject=pdf_subj,
                        topic=pdf_top,
                        difficulty="Medium",
                        questions=prop_state["items"],
                        source_filename=doc_choices[int(sel_pdf)],
                    )
                    st.toast("Saved unapproved PDF candidates into Question Bank (`needs_review`).")
                    st.session_state.pop("cb_pdf_proposed", None)
                    st.rerun()


def _render_plotly_galaxy(vm: Any) -> None:
    """Render deterministic 2D Plotly map for sources, concepts, untested zones, and questions."""
    if not vm.nodes:
        st.markdown(
            render_alert("info", "Galaxy Empty Under Current Filters", "Upload course materials or create/import questions to populate the Knowledge Galaxy."),
            unsafe_allow_html=True,
        )
        return

    node_lookup = {n.node_id: n for n in vm.nodes}
    fig = go.Figure()

    edge_x: list[float | None] = []
    edge_y: list[float | None] = []
    for edge in vm.edges:
        n1 = node_lookup.get(edge.from_id)
        n2 = node_lookup.get(edge.to_id)
        if n1 and n2:
            edge_x.extend([n1.x, n2.x, None])
            edge_y.extend([n1.y, n2.y, None])
    if edge_x:
        fig.add_trace(
            go.Scatter(
                x=edge_x,
                y=edge_y,
                mode="lines",
                line={"width": 1, "color": "rgba(148, 163, 184, 0.28)"},
                hoverinfo="none",
                name="Relationships",
            )
        )

    specs = [
        ("source", "Course Materials", "#38BDF8", "diamond", 15),
        ("concept", "Covered Concepts", "#A5B4FC", "circle", 12),
        ("untested_zone", "Untested Syllabus Zones", "#F59E0B", "star", 16),
        ("approved_question", "Approved Questions", "#10B981", "circle", 10),
        ("verified_question", "Verified (Pending Approval)", "#6366F1", "square", 10),
        ("draft_question", "Draft / Unverified Questions", "#F43F5E", "triangle-up", 10),
    ]
    for kind, trace_name, color, symbol, msize in specs:
        group = [n for n in vm.nodes if n.node_kind == kind]
        if not group:
            continue
        fig.add_trace(
            go.Scatter(
                x=[n.x for n in group],
                y=[n.y for n in group],
                mode="markers+text" if kind in ("source", "untested_zone") else "markers",
                text=[n.label[:24] for n in group] if kind in ("source", "untested_zone") else None,
                textposition="top center",
                textfont={"size": 10, "color": "#CBD5E1"},
                hovertext=[n.hover_text for n in group],
                hoverinfo="text",
                marker={
                    "size": msize,
                    "color": color,
                    "symbol": symbol,
                    "line": {"width": 1, "color": "#0B0F19"},
                },
                name=f"{trace_name} ({len(group)})",
            )
        )

    x_title = (
        "Semantic PCA Dim 1 (unitless embedding projection)"
        if vm.is_semantic_projection
        else "Topic / Lexical Axis X (metadata layout)"
    )
    y_title = (
        "Semantic PCA Dim 2 (unitless embedding projection)"
        if vm.is_semantic_projection
        else "Topic / Lexical Axis Y (metadata layout)"
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0E1525",
        plot_bgcolor="#0E1525",
        height=460,
        margin={"l": 16, "r": 16, "t": 28, "b": 24},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.01, "xanchor": "left", "x": 0},
        xaxis={"showgrid": True, "gridcolor": "rgba(255,255,255,0.05)", "zeroline": False, "title": x_title},
        yaxis={"showgrid": True, "gridcolor": "rgba(255,255,255,0.05)", "zeroline": False, "title": y_title},
    )
    st.plotly_chart(fig, width="stretch", key="cb_galaxy_plotly")
    st.caption(
        "Spatial proximity reflects cosine/lexical similarity in the active vector space (not a graded exam metric). "
        "Hover any node for exact coverage status, Bloom level, and evidence receipt counts."
    )


def _retry_gap_fill_in_mock(
    *,
    subject: str,
    topic: str,
    difficulty: str,
    num_questions: int,
    subject_scope: str | None,
    document_ids: list[int] | None,
    force_off: bool,
) -> None:
    """Switch engine state cleanly BEFORE widgets instantiate, then run grounded gap fill in Mock Mode."""
    st.session_state["user_engine_pref"] = "Mock Mode"
    st.session_state["use_mock_mode"] = True
    st.session_state["sidebar_engine_mode"] = "Mock Mode"
    st.session_state.pop("cb_gap_error", None)
    try:
        res = fill_syllabus_gap(
            subject=subject,
            topic=topic,
            difficulty=difficulty,
            num_questions=num_questions,
            subject_scope=subject_scope,
            document_ids=document_ids,
            force_mock=True,
            force_offline_embeddings=force_off,
        )
        st.session_state["cb_last_gap_fill"] = res.model_dump()
        if not res.refused and res.retrieval is not None:
            st.session_state["cb_last_retrieval"] = res.retrieval.model_dump()
    except (QuizGenerationError, ValidationError, ValueError, sqlite3.Error) as exc:
        st.session_state["cb_gap_error"] = config.redact_secret(str(exc))


def _render_knowledge_galaxy() -> None:
    """Section D: Interactive Knowledge Galaxy + Coverage Heatmap + Gap Fill + Duplicate Clusters."""
    all_docs = list_source_documents(include_archived=True)
    all_bank = db.get_question_bank()
    subjects = ["All subjects"] + sorted(
        {str(d["subject"]) for d in all_docs} | {str(q["subject"]) for q in all_bank}
    )
    doc_options: list[int | None] = [None] + [int(d["document_id"]) for d in all_docs]
    doc_names = {int(d["document_id"]): f"#{d['document_id']} · {d['original_filename']}" for d in all_docs}

    with st.container(border=True):
        f1, f2, f3 = st.columns(3, gap="medium")
        with f1:
            g_subj = st.selectbox("Subject", options=subjects, key="cb_gx_subj")
        with f2:
            g_topic = st.text_input("Topic Keyword", key="cb_gx_topic", placeholder="Filter topic or concept")
        with f3:
            g_src = st.selectbox(
                "Source Material",
                options=doc_options,
                format_func=lambda k: "All Sources" if k is None else doc_names.get(int(k), f"Doc #{k}"),
                key="cb_gx_src",
            )

        f4, f5, f6 = st.columns(3, gap="medium")
        with f4:
            g_diff = st.selectbox("Difficulty", options=["All", "Easy", "Medium"], key="cb_gx_diff")
        with f5:
            g_app = st.selectbox("Approval Status", options=["All", "Approved only", "Draft / Review only"], key="cb_gx_approval")
        with f6:
            ret_opts = ["Auto (Configured Provider or Offline)", "Force Offline Lexical"]
            g_ret = st.selectbox("Retrieval / Vector Mode", options=ret_opts, key="cb_gx_ret_mode")

    force_off = g_ret == "Force Offline Lexical"
    st.session_state["cb_force_offline_emb"] = force_off

    vm = build_knowledge_galaxy(
        subject_filter=g_subj,
        topic_filter=g_topic,
        source_filter_id=g_src,
        difficulty_filter=g_diff,
        approval_filter=g_app,
        force_offline_embeddings=force_off,
    )
    h = vm.health_summary

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Source Materials", str(h["total_documents"]), hint=f"{h['indexed_documents']} indexed · {h['partial_documents']} partial", accent="indigo"),
                render_kpi_card("Approved Questions", str(h["approved_questions"]), hint=f"{h.get('verified_questions', 0)} verified · {h['draft_questions']} draft", accent="mint"),
                render_kpi_card("Untested Syllabus Zones", str(h["untested_zones"]), hint="Ready for Fill This Gap", accent="amber"),
                render_kpi_card("Near-Duplicate Clusters", str(h["duplicate_clusters"]), hint=f"{h['compatible_vectors']} compatible vectors", accent="rose" if h["duplicate_clusters"] else "slate"),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    proj_kind = "valid" if vm.is_semantic_projection else "mock"
    st.markdown(
        f'<div class="oa-pill-row" style="margin:4px 0 8px 0;">'
        f"{render_status_pill(vm.projection_mode, kind=proj_kind)} "
        f"{render_status_pill(f'Space: {vm.embedding_space_label}', kind='info')}</div>",
        unsafe_allow_html=True,
    )
    if h.get("incompatible_vectors", 0) > 0:
        st.markdown(
            render_alert(
                "warn",
                "Embedding Model / Dimension Mismatch Detected",
                f"{h['incompatible_vectors']} stored vector(s) belong to a different embedding space and were excluded to prevent invalid comparisons.",
            ),
            unsafe_allow_html=True,
        )
        if st.button("Re-index All Chunks Under Current Embedding Provider", key="cb_gx_reindex_btn"):
            res = SQLiteVectorStore().reindex_all_chunks(get_active_embedding_provider(force_offline=force_off))
            st.toast(f"Re-indexed {res['reindexed_chunks']} chunks ({res['space']}).")
            st.rerun()

    _render_plotly_galaxy(vm)

    tab_gap, tab_src, tab_q, tab_heat, tab_dup = st.tabs(
        [
            "Untested Zones & Fill This Gap",
            "Inspect Source Node",
            "Inspect Question & Evidence",
            "Coverage Heatmap",
            "Duplicate Clusters",
        ]
    )

    with tab_gap:
        st.markdown("#### Grounded Gap Fill (`Fill this gap`)")
        zone_names = [z["concept"] for z in vm.untested_zones]
        custom_gap = st.text_input(
            "Target Syllabus Gap / Topic",
            value=zone_names[0] if zone_names else (g_topic or "Deadlocks & Synchronization"),
            key="cb_gap_topic_input",
        )
        if zone_names:
            picked_zone = st.selectbox("Detected Untested Syllabus Zones", options=zone_names, key="cb_gap_zone_pick")
            active_gap_topic = custom_gap if custom_gap != zone_names[0] else picked_zone
        else:
            st.caption("No untested zones detected from current chunk headings — enter any topic below to test grounded retrieval.")
            active_gap_topic = custom_gap

        gc1, gc2, gc3 = st.columns([1.1, 0.9, 1.0], gap="medium", vertical_alignment="bottom")
        with gc1:
            gap_diff = st.segmented_control("Difficulty", options=["Easy", "Medium"], default="Easy", key="cb_gap_diff") or "Easy"
        with gc2:
            gap_cnt = st.slider("Draft Questions", min_value=1, max_value=10, value=5, key="cb_gap_count")
        with gc3:
            gap_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))
            if st.button("Fill This Gap (Grounded Draft)", type="primary", key="cb_gap_fill_btn", width="stretch"):
                try:
                    with st.spinner("Retrieving supporting Course Brain chunks and drafting grounded items..."):
                        res = fill_syllabus_gap(
                            subject=g_subj if g_subj != "All subjects" else "General Course Material",
                            topic=active_gap_topic,
                            difficulty=gap_diff,
                            num_questions=int(gap_cnt),
                            subject_scope=g_subj if g_subj != "All subjects" else None,
                            document_ids=[int(g_src)] if g_src is not None else None,
                            force_mock=gap_mock,
                            force_offline_embeddings=force_off,
                        )
                    st.session_state["cb_last_gap_fill"] = res.model_dump()
                    st.session_state.pop("cb_gap_error", None)
                    if not res.refused and res.retrieval is not None:
                        st.session_state["cb_last_retrieval"] = res.retrieval.model_dump()
                    st.rerun()
                except (QuizGenerationError, ValidationError, ValueError, sqlite3.Error) as exc:
                    err_detail = config.redact_secret(str(exc))
                    st.session_state["cb_gap_error"] = err_detail
                    st.rerun()

        gap_err = st.session_state.get("cb_gap_error")
        if gap_err:
            st.markdown(
                render_alert("error", "Grounded Gap Fill Error", str(gap_err)),
                unsafe_allow_html=True,
            )
            if not gap_mock:
                st.button(
                    "Switch to Mock Mode & Retry Gap Fill",
                    key="cb_gap_retry_mock_btn",
                    on_click=_retry_gap_fill_in_mock,
                    kwargs={
                        "subject": g_subj if g_subj != "All subjects" else "General Course Material",
                        "topic": active_gap_topic,
                        "difficulty": gap_diff,
                        "num_questions": int(gap_cnt),
                        "subject_scope": g_subj if g_subj != "All subjects" else None,
                        "document_ids": [int(g_src)] if g_src is not None else None,
                        "force_off": force_off,
                    },
                )

        last_gap = st.session_state.get("cb_last_gap_fill")
        if last_gap:
            if last_gap["refused"]:
                st.markdown(
                    render_alert("warn", "Grounded Generation Refused (Insufficient Evidence)", str(last_gap["refusal_reason"])),
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    render_alert(
                        "valid",
                        f"Draft Quiz #{last_gap['draft_quiz_id']} Created (`needs_review`)",
                        f"Generated {len(last_gap['generated_questions'])} chunk-grounded question(s) in {last_gap['latency_ms']:.1f} ms ({last_gap['mode']}). Draft remains hidden from Student Portal until published.",
                    ),
                    unsafe_allow_html=True,
                )
                for idx, gq in enumerate(last_gap["generated_questions"], start=1):
                    st.markdown(
                        render_question_card(idx, len(last_gap["generated_questions"]), gq, gap_diff, show_answer=True),
                        unsafe_allow_html=True,
                    )
                    ev = (gq.get("evidence_refs") or [{}])[0]
                    st.caption(
                        f"Evidence Receipt · Chunk #{ev.get('chunk_id')} ({ev.get('verification_method')}): "
                        f"\"{str(ev.get('evidence_quote', ''))[:160]}\""
                    )

                p1, p2 = st.columns(2, gap="medium")
                with p1:
                    if st.button(
                        "Review Receipts & Approve Draft →",
                        key=f"cb_open_rcpt_{last_gap['draft_quiz_id']}",
                        type="primary",
                        width="stretch",
                    ):
                        st.session_state["receipts_selected_quiz_id"] = int(last_gap["draft_quiz_id"])
                        st.session_state["_rcpt_apply_preselect"] = True
                        st.session_state["active_workspace"] = "Create Quiz"
                        st.session_state["workspace"] = "Create Quiz"
                        st.session_state["builder_mode"] = "Receipts & Approval"
                        st.session_state["_prev_builder_mode"] = "Receipts & Approval"
                        st.rerun()
                with p2:
                    st.button(
                        "Open in Retrieval Inspector →",
                        key="cb_open_ret_insp_btn",
                        width="stretch",
                        on_click=_switch_sub_view,
                        args=("Retrieval Inspector",),
                    )

    with tab_src:
        if not all_docs:
            st.caption("No source documents indexed.")
        else:
            sel_src = st.selectbox(
                "Select Source Node",
                options=[int(d["document_id"]) for d in all_docs],
                format_func=lambda k: doc_names.get(int(k), f"Doc #{k}"),
                key="cb_gx_inspect_src",
            )
            chunks = get_document_chunks(int(sel_src))
            st.caption(f"Document #{sel_src} · {len(chunks)} chunk(s)")
            for ch in chunks[:15]:
                with st.expander(f"Chunk #{ch['chunk_id']} · {ch['source_locator']}", expanded=False):
                    st.text(ch["content"])

    with tab_q:
        if not all_bank:
            st.caption("No stored questions available.")
        else:
            q_lookup = {int(q["question_id"]): q for q in all_bank}
            sel_q = st.selectbox(
                "Select Question Node",
                options=list(q_lookup.keys()),
                format_func=lambda qid: f"Q#{qid} [{q_lookup[qid]['review_status']}] · {q_lookup[qid]['subject']} — {str(q_lookup[qid]['question_text'])[:70]}",
                key="cb_gx_inspect_q",
            )
            q_obj = q_lookup[int(sel_q)]
            st.markdown(
                render_question_card(1, 1, q_obj, str(q_obj["difficulty"]), show_answer=True),
                unsafe_allow_html=True,
            )
            wf_pill_lbl = f"Workflow: {q_obj['workflow_status']}"
            audit_pill_lbl = (
                f"Audit: {float(q_obj['quality_score']):.1f}/100 ({q_obj.get('audit_mode') or 'RULE-BASED'})"
                if q_obj.get("quality_score") is not None
                else ""
            )
            st.markdown(
                f'<div class="oa-pill-row" style="margin:6px 0;">'
                f"{render_provenance_badge(q_obj.get('provenance'), q_obj.get('review_status'))} "
                f"{render_receipt_badge(q_obj.get('evidence_status'), q_obj.get('review_status'))} "
                f"{render_status_pill(wf_pill_lbl, kind='info')} "
                + (
                    render_status_pill(
                        audit_pill_lbl,
                        kind="valid" if str(q_obj.get("audit_verdict")) == "pass" else "warn",
                    )
                    if audit_pill_lbl
                    else ""
                )
                + "</div>",
                unsafe_allow_html=True,
            )
            ev_list = db.get_question_evidence_details(int(sel_q))
            if ev_list:
                for ev in ev_list:
                    is_exact = str(ev["verification_method"]) == "exact_substring"
                    alert_kind = "valid" if is_exact else "error"
                    arch_txt = " [ARCHIVED SOURCE]" if ev.get("ingestion_status") == "archived" else ""
                    st.markdown(
                        render_alert(
                            alert_kind,
                            f"Receipt · {ev['original_filename']}{arch_txt} ({ev['source_locator']})",
                            f"Method: `{ev['verification_method']}` · Quote: \"{ev['evidence_quote']}\"",
                        ),
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No external course-chunk receipt attached (authored/imported outside RAG pipeline).")

    with tab_heat:
        st.markdown("#### Topic × Difficulty Coverage Heatmap")
        if not vm.coverage_rows:
            st.caption("No topic coverage rows yet.")
        else:
            topics_ordered = sorted({r["topic"] for r in vm.coverage_rows})[:20]
            diffs = ["Easy", "Medium"]
            z_vals = []
            for top in topics_ordered:
                row_vals = [
                    sum(r["total"] for r in vm.coverage_rows if r["topic"] == top and r["difficulty"] == d)
                    for d in diffs
                ]
                z_vals.append(row_vals)
            hm = go.Figure(
                data=go.Heatmap(
                    z=z_vals,
                    x=diffs,
                    y=topics_ordered,
                    colorscale="Viridis",
                    text=z_vals,
                    texttemplate="%{text}",
                )
            )
            hm.update_layout(
                template="plotly_dark",
                paper_bgcolor="#0E1525",
                plot_bgcolor="#0E1525",
                height=max(260, min(520, 42 * len(topics_ordered) + 80)),
                margin={"l": 16, "r": 16, "t": 20, "b": 16},
            )
            st.plotly_chart(hm, width="stretch", key="cb_heatmap_plotly")
            st.dataframe(vm.coverage_rows, width="stretch", hide_index=True)

        st.divider()
        st.markdown("#### Knowledge Galaxy Coverage Audit History")
        if vm.coverage_history:
            st.dataframe(
                [
                    {
                        "time": ev.get("created_at_local") or ev.get("created_at"),
                        "action": ev["action"],
                        "subject": ev["subject"],
                        "concept": ev["concept"],
                        "question_id": f"Q#{ev['question_id']}",
                        "source_material": ev.get("source_filename") or "N/A",
                        "actor": ev["actor"],
                    }
                    for ev in vm.coverage_history
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption(
                "Coverage history logs appear here as newly grounded questions or Self-Healing revisions receive explicit Faculty approval."
            )

    with tab_dup:
        st.markdown("#### Suspected Near-Duplicate Clusters")
        if not vm.duplicate_clusters:
            st.markdown(
                render_alert("valid", "Zero Duplicate Clusters Detected", "No pairs exceeded the similarity threshold."),
                unsafe_allow_html=True,
            )
        else:
            sel_cl = st.selectbox(
                "Inspect Cluster",
                options=range(len(vm.duplicate_clusters)),
                format_func=lambda idx: f"{vm.duplicate_clusters[idx]['cluster_id']} ({vm.duplicate_clusters[idx]['similarity']:.0%} sim) · {vm.duplicate_clusters[idx]['subject']} ({len(vm.duplicate_clusters[idx]['items'])} items)",
                key="cb_dup_cluster_select",
            )
            cluster = vm.duplicate_clusters[int(sel_cl)]
            for idx, item in enumerate(cluster["items"], start=1):
                qid = int(item["question_id"])
                with st.container(border=True):
                    st.markdown(
                        render_question_card(idx, len(cluster["items"]), item, str(item["difficulty"]), show_answer=True),
                        unsafe_allow_html=True,
                    )
                    ca, cb = st.columns(2, gap="small")
                    with ca:
                        if st.button(f"Mark Distinct / Approve Q#{qid}", key=f"cb_dup_app_{qid}"):
                            db.update_question_review_status(qid, "approved", None)
                            st.rerun()
                    with cb:
                        if st.button(f"Flag / Reject Q#{qid}", key=f"cb_dup_rej_{qid}"):
                            db.update_question_review_status(qid, "rejected", item.get("duplicate_flag"))
                            st.rerun()


def _render_retrieval_inspector() -> None:
    """Section E: Transparent RAG/Retrieval Inspector (mirrors Pydantic Schema Inspector)."""
    with st.container(border=True):
        st.markdown("### Retrieval & Grounding Inspector")
        all_docs = list_source_documents(include_archived=False)
        doc_opts: list[int | None] = [None] + [int(d["document_id"]) for d in all_docs]
        doc_names = {int(d["document_id"]): f"#{d['document_id']} · {d['original_filename']}" for d in all_docs}
        subjs = ["All subjects"] + sorted({str(d["subject"]) for d in all_docs})

        r1, r2, r3, r4 = st.columns([1.6, 0.9, 1.0, 0.7], gap="medium", vertical_alignment="bottom")
        with r1:
            q_text = st.text_input("Retrieval Query", value="Deadlocks synchronization virtual memory", key="cb_ret_query")
        with r2:
            r_subj = st.selectbox("Subject", options=subjs, key="cb_ret_subj")
        with r3:
            r_doc = st.selectbox(
                "Source Filter",
                options=doc_opts,
                format_func=lambda k: "All Documents" if k is None else doc_names.get(int(k), f"Doc #{k}"),
                key="cb_ret_doc",
            )
        with r4:
            r_k = st.number_input("top_k", min_value=1, max_value=20, value=6, key="cb_ret_topk")

        force_off = st.checkbox("Force Offline Lexical Mode (FTS5 + Hashed TF-IDF)", value=False, key="cb_ret_force_off")
        if st.button("Run Hybrid Retrieval", type="primary", key="cb_ret_run_btn", width="stretch"):
            out = retrieve_chunks(
                q_text,
                subject=None if r_subj == "All subjects" else r_subj,
                document_ids=[int(r_doc)] if r_doc is not None else None,
                top_k=int(r_k),
                force_offline=bool(force_off),
            )
            st.session_state["cb_last_retrieval"] = out.model_dump()

    ret_data = st.session_state.get("cb_last_retrieval")
    if ret_data:
        mode_kind = "valid" if "NEURAL" in str(ret_data["retrieval_mode"]) else "mock"
        st.markdown(
            f'<div class="oa-pill-row" style="margin:8px 0;">'
            f"{render_status_pill(str(ret_data['retrieval_mode']), kind=mode_kind)} "
            f"{render_status_pill('FTS5: Active ✓' if ret_data['fts_used'] else 'FTS5 Fallback', kind='valid' if ret_data['fts_used'] else 'warn')} "
            f"{render_status_pill(str(ret_data['embedding_space_label']), kind='info')}</div>",
            unsafe_allow_html=True,
        )
        if ret_data.get("warning"):
            st.markdown(render_alert("warn", "Retrieval Advisory", str(ret_data["warning"])), unsafe_allow_html=True)

        hits = ret_data.get("hits", [])
        if not hits:
            st.markdown(render_alert("info", "0 Supporting Chunks Returned", "No indexed chunks matched your query."), unsafe_allow_html=True)
        else:
            st.dataframe(
                [
                    {
                        "chunk_id": h["chunk_id"],
                        "source": h["original_filename"],
                        "locator": h["source_locator"],
                        "keyword_score": h["keyword_score"],
                        "vector_score": h["vector_score"],
                        "fusion_score": h["fusion_score"],
                        "snippet": h["snippet"],
                    }
                    for h in hits
                ],
                width="stretch",
                hide_index=True,
            )

    last_gap = st.session_state.get("cb_last_gap_fill")
    if last_gap and not last_gap.get("refused"):
        st.divider()
        st.markdown("### Last Grounded Generation Trace (`Fill this gap`)")
        tok = last_gap.get("token_usage")
        tok_str = (
            f"{tok.get('total_tokens', 'N/A')} total"
            if isinstance(tok, dict)
            else "N/A (not returned)"
        )
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Model / Mode", str(last_gap["model_used"]), hint=str(last_gap["mode"]), accent="indigo"),
                    render_kpi_card("Latency", f"{last_gap['latency_ms']:.1f} ms", accent="live"),
                    render_kpi_card("Token Usage", tok_str, accent="slate"),
                    render_kpi_card("Validation Verdict", str(last_gap["validation_verdict"]), accent="mint"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        with st.expander("Exact Redacted Context Passed to Generator", expanded=False):
            st.code(str(last_gap.get("prompt_context") or ""), language="xml")
        with st.expander("Validated Output JSON", expanded=False):
            st.code(str(last_gap.get("raw_output") or "{}"), language="json")


def render() -> None:
    """Render Faculty Course Brain & Knowledge Galaxy workspace."""
    db.init_course_brain_db()
    fts_ok = db.has_fts5()
    emb_live = config.has_live_embeddings()
    counts = db.course_brain_table_counts()

    st.markdown(
        render_page_header(
            title="Course Brain & Knowledge Galaxy",
            subtitle="Ingest course documents into hybrid FTS5 + vector storage, import structured question banks, inspect syllabus gaps, and draft grounded MCQs.",
            eyebrow="FACULTY PORTAL · COURSE BRAIN",
            pills_html=(
                f"{render_status_pill('FTS5 ACTIVE ✓' if fts_ok else 'LEXICAL FALLBACK', kind='valid' if fts_ok else 'warn')} "
                f"{render_status_pill('LIVE EMBEDDINGS' if emb_live else 'OFFLINE LEXICAL RETRIEVAL', kind='live' if emb_live else 'mock')}"
            ),
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("course_brain_tab") not in _SUB_VIEWS:
        st.session_state["course_brain_tab"] = st.session_state.get("_prev_course_brain_tab", "Course Materials")

    selected_sub = (
        st.segmented_control(
            "Course Brain Workspace",
            options=list(_SUB_VIEWS),
            key="course_brain_tab",
            on_change=_keep_sub_view,
        )
        or st.session_state.get("_prev_course_brain_tab", "Course Materials")
    )

    if selected_sub != "Knowledge Galaxy":
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Source Documents", str(counts["source_documents"]), accent="indigo"),
                    render_kpi_card("Indexed Chunks", str(counts["source_chunks"]), accent="live"),
                    render_kpi_card("Stored Embeddings", str(counts["chunk_embeddings"]), accent="mint"),
                    render_kpi_card("Evidence Receipts", str(counts["question_evidence"]), accent="amber"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )

    if selected_sub == "Course Materials":
        _render_course_materials()
    elif selected_sub == "Question Bank Import":
        _render_bank_import()
    elif selected_sub == "Knowledge Galaxy":
        _render_knowledge_galaxy()
    else:
        _render_retrieval_inspector()
