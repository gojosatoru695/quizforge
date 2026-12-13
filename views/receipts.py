"""Faculty Approval Queue (`Receipts & Approval`) for grounded drafts, evidence & audit review."""

from __future__ import annotations

import html
import sqlite3
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
import streamlit as st

import config
import db
from services.evidence_service import find_highlight_span
from services.grounded_generator import rewrite_candidate_once
from styles import (
    render_alert,
    render_audit_score_card,
    render_highlighted_excerpt,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_provenance_badge,
    render_question_card,
    render_receipt_badge,
    render_status_pill,
)


def _open_course_brain_source(document_id: int) -> None:
    st.session_state["active_workspace"] = "Course Brain"
    st.session_state["workspace"] = "Course Brain"
    st.session_state["course_brain_tab"] = "Course Materials"
    st.session_state["cb_open_doc_id"] = int(document_id)


def _open_student_preview(quiz_id: int) -> None:
    st.session_state["faculty_preview_mode"] = True
    st.session_state["active_role"] = "student"
    st.session_state["active_workspace"] = "My Assessments"
    st.session_state["workspace"] = "My Assessments"
    st.session_state["student_active_quiz_id"] = int(quiz_id)
    st.session_state["active_quiz_id"] = int(quiz_id)
    st.session_state["student_stage"] = "instructions"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex


def _sync_receipt_filter_keys() -> None:
    if st.session_state.get("rcpt_review_filter") is None:
        st.session_state["rcpt_review_filter"] = "All"
    if st.session_state.get("rcpt_ev_filter") is None:
        st.session_state["rcpt_ev_filter"] = "All"


def render() -> None:
    """Render the Faculty Receipts & Approval review workspace cleanly."""
    st.markdown(
        render_page_header(
            title="Receipts & Approval Queue",
            subtitle="Inspect verbatim chunk quotes, independent 10-dimension audit rubrics, style examples, and approve drafts before publishing.",
            eyebrow="FACULTY PORTAL · RECEIPTS & AUDIT QUEUE",
            pills_html=(
                f"{render_status_pill('EXPLICIT FACULTY GATE', kind='valid')} "
                f"{render_status_pill('IMMUTABLE VERSIONING', kind='info')}"
            ),
        ),
        unsafe_allow_html=True,
    )

    flash_ok = st.session_state.pop("_receipts_flash_ok", None)
    flash_err = st.session_state.pop("_receipts_flash_err", None)
    if flash_ok:
        st.markdown(render_alert("valid", "Action Completed", str(flash_ok)), unsafe_allow_html=True)
    if flash_err:
        st.markdown(render_alert("error", "Action Blocked", str(flash_err)), unsafe_allow_html=True)

    try:
        all_quizzes = db.get_all_quizzes()
        full_queue = db.get_receipts_queue()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Receipts Queue Unavailable", config.redact_secret(str(exc))),
            unsafe_allow_html=True,
        )
        return

    grounded_or_draft_quizzes = [
        q
        for q in all_quizzes
        if str(q.get("workflow_status")) == "draft"
        or str(q.get("source_type")) in ("ai_grounded", "adaptive")
        or any(
            int(item["quiz_id"]) == int(q["quiz_id"]) and len(item.get("evidence_list") or []) > 0
            for item in full_queue
        )
    ]

    if not full_queue:
        st.markdown(
            render_alert(
                "info",
                "No Questions in Receipts Queue",
                "Generate a Course-Grounded quiz or fill a Knowledge Galaxy gap to inspect evidence receipts and audit scores.",
            ),
            unsafe_allow_html=True,
        )
        return

    # KPI Summary Strip
    pending_cnt = sum(1 for x in full_queue if x["review_status"] in ("needs_review", "draft"))
    verified_cnt = sum(1 for x in full_queue if x["evidence_status"] == "evidence_verified")
    approved_cnt = sum(1 for x in full_queue if x["review_status"] == "approved")
    rejected_cnt = sum(1 for x in full_queue if x["review_status"] == "rejected")
    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Pending Review", str(pending_cnt), hint="Requires Faculty Gate", accent="amber"),
                render_kpi_card("Evidence Verified", str(verified_cnt), hint="Normalized substring match", accent="live"),
                render_kpi_card("Faculty Approved", str(approved_cnt), hint="Cleared for publishing", accent="mint"),
                render_kpi_card("Rejected / Blocked", str(rejected_cnt), hint="Excluded from Student Portal", accent="rose" if rejected_cnt else "slate"),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    quiz_choices: list[int | None] = [None] + [int(q["quiz_id"]) for q in grounded_or_draft_quizzes]
    # Include any preselected quiz even if not yet filtered above
    pre_qid = st.session_state.get("receipts_selected_quiz_id")
    if pre_qid is not None and int(pre_qid) not in [x for x in quiz_choices if x is not None]:
        if any(int(q["quiz_id"]) == int(pre_qid) for q in all_quizzes):
            quiz_choices.append(int(pre_qid))

    quiz_lookup = {int(q["quiz_id"]): q for q in all_quizzes}

    def _fmt_quiz_opt(val: int | None) -> str:
        if val is None:
            return "All Grounded & Audited Questions"
        q = quiz_lookup.get(int(val))
        if not q:
            return f"Quiz #{val}"
        return f"#{val} ({q['workflow_status'].upper()}) · {q['subject']} — {q['topic']} · {q['question_count']} Qs"

    _sync_receipt_filter_keys()
    with st.container(border=True):
        fc1, fc2, fc3 = st.columns([1.6, 0.8, 0.9], gap="medium")
        with fc1:
            if pre_qid in quiz_choices and st.session_state.get("_rcpt_apply_preselect", False):
                st.session_state["rcpt_quiz_sel"] = pre_qid
                st.session_state["_rcpt_apply_preselect"] = False
            elif st.session_state.get("rcpt_quiz_sel") not in quiz_choices:
                st.session_state["rcpt_quiz_sel"] = quiz_choices[1] if len(quiz_choices) > 1 else None
            selected_quiz_id = st.selectbox(
                "Target Draft / Quiz",
                options=quiz_choices,
                format_func=_fmt_quiz_opt,
                key="rcpt_quiz_sel",
            )
        with fc2:
            rev_filter = st.selectbox(
                "Review Status",
                options=["All", "needs_review", "approved", "rejected", "draft"],
                key="rcpt_review_filter",
            )
        with fc3:
            ev_filter = st.selectbox(
                "Receipt Status",
                options=["All", "evidence_verified", "evidence_failed", "evidence_missing", "faculty_approved"],
                key="rcpt_ev_filter",
            )

    filtered_items = db.get_receipts_queue(
        quiz_id=selected_quiz_id,
        review_status=rev_filter,
        evidence_status=ev_filter,
    )

    # Draft Publish Readiness Panel when a single quiz is selected
    if selected_quiz_id is not None:
        quiz_all_items = db.get_receipts_queue(quiz_id=selected_quiz_id)
        quiz_hdr = quiz_lookup.get(int(selected_quiz_id), {})
        wf_status = str(quiz_hdr.get("workflow_status") or "draft")
        total_q = len(quiz_all_items)
        app_q = sum(1 for x in quiz_all_items if x["review_status"] == "approved")
        rej_q = sum(1 for x in quiz_all_items if x["review_status"] == "rejected")
        unrev_q = total_q - app_q - rej_q

        with st.container(border=True):
            pc1, pc2 = st.columns([1.6, 1.0], gap="medium", vertical_alignment="center")
            with pc1:
                st.markdown(
                    f"**Quiz #{selected_quiz_id} (`{quiz_hdr.get('quiz_code', f'DRAFT-{selected_quiz_id:05d}')}`)** "
                    f"— {quiz_hdr.get('subject', '')} · {quiz_hdr.get('topic', '')} "
                    f"(`{wf_status.upper()}` · {app_q}/{total_q} Approved · {unrev_q} Pending · {rej_q} Rejected)"
                )
            with pc2:
                if wf_status == "published":
                    st.button(
                        "Preview in Student Portal →",
                        key=f"rcpt_stu_prev_{selected_quiz_id}",
                        width="stretch",
                        on_click=_open_student_preview,
                        args=(int(selected_quiz_id),),
                    )
                else:
                    import scoring as _scoring

                    q_settings = db.get_quiz_settings(int(selected_quiz_id))
                    rc_h = st.checkbox(
                        "Enable Hint Ladder on publish",
                        value=bool(q_settings["hints_enabled"]),
                        key=f"rcpt_hints_en_{selected_quiz_id}",
                    )
                    rc_p = st.selectbox(
                        "Credit Schedule Preset",
                        options=list(_scoring.HINT_CREDIT_PRESETS.keys()),
                        index=list(_scoring.HINT_CREDIT_PRESETS.keys()).index(str(q_settings["credit_preset"])),
                        format_func=lambda k: _scoring.HINT_CREDIT_PRESETS[k]["label"],
                        key=f"rcpt_credit_preset_{selected_quiz_id}",
                        disabled=not bool(rc_h),
                    )
                    if st.button(
                        "Publish Approved Quiz →",
                        key=f"rcpt_pub_btn_{selected_quiz_id}",
                        type="primary",
                        width="stretch",
                    ):
                        try:
                            db.save_quiz_settings(
                                int(selected_quiz_id),
                                hints_enabled=bool(rc_h),
                                credit_preset=str(rc_p),
                            )
                            code = db.publish_draft_quiz(int(selected_quiz_id))
                            st.session_state["_receipts_flash_ok"] = (
                                f"Published Quiz #{selected_quiz_id} as `{code}` cleanly to Student Portal."
                            )
                            st.rerun()
                        except ValueError as exc:
                            st.session_state["_receipts_flash_err"] = str(exc)
                            st.rerun()
                    if app_q >= 5 and rej_q > 0 and unrev_q == 0:
                        if st.button(
                            f"Exclude {rej_q} Rejected & Publish {app_q} Approved →",
                            key=f"rcpt_pub_excl_btn_{selected_quiz_id}",
                            width="stretch",
                        ):
                            try:
                                db.save_quiz_settings(
                                    int(selected_quiz_id),
                                    hints_enabled=bool(rc_h),
                                    credit_preset=str(rc_p),
                                )
                                moved_n = db.detach_rejected_questions(int(selected_quiz_id), actor="faculty")
                                code = db.publish_draft_quiz(int(selected_quiz_id))
                                st.session_state["_receipts_flash_ok"] = (
                                    f"Archived {moved_n} rejected item(s) and published {app_q} approved question(s) as `{code}`."
                                )
                                st.rerun()
                            except (ValueError, sqlite3.Error) as exc:
                                st.session_state["_receipts_flash_err"] = config.redact_secret(str(exc))
                                st.rerun()
                    elif rej_q > 0 and app_q < 5:
                        st.caption(
                            f"Need >= 5 approved questions to publish ({app_q} approved, {rej_q} rejected). Edit or add bank items first."
                        )

    if not filtered_items:
        st.markdown(
            render_alert("info", "No Matching Receipt Items", "Adjust the Target Quiz or Receipt filters above."),
            unsafe_allow_html=True,
        )
        return

    st.caption(f"Showing {len(filtered_items)} candidate / bank question(s) (newest quiz first).")
    force_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))

    for idx, item in enumerate(filtered_items[:25], start=1):
        qid = int(item["question_id"])
        wf_stat = str(item.get("workflow_status") or "draft")
        rev_stat = str(item.get("review_status") or "needs_review")
        ev_stat = str(item.get("evidence_status") or "evidence_missing")
        prov = str(item.get("provenance") or "ai_draft")
        repair_cnt = int(item.get("repair_count") or 0)
        attempt_cnt = int(item.get("attempt_count") or 0)
        ev_list = list(item.get("evidence_list") or [])
        latest_audit = item.get("latest_audit")
        style_ids = list(item.get("style_example_ids") or [])
        dup_flag = str(item.get("duplicate_flag") or "")
        supersedes = item.get("supersedes_question_id")

        with st.container(border=True):
            bloom_lbl = f"Bloom: {item.get('bloom_level', 'Understand')}"
            style_lbl = f"Style: {item.get('question_style', 'Conceptual')}"
            pills = (
                f"{render_provenance_badge(prov, rev_stat)} "
                f"{render_receipt_badge(ev_stat, rev_stat, ev_list[0]['verification_method'] if ev_list else None)} "
                f"{render_status_pill(f'Workflow: {wf_stat.upper()}', kind='info')} "
                f"{render_status_pill(bloom_lbl, kind='live')} "
                f"{render_status_pill(style_lbl, kind='info')} "
            )
            if repair_cnt > 0:
                pills += render_status_pill(f"Rewritten ({repair_cnt}/1)", kind="warn") + " "
            if attempt_cnt > 0:
                pills += render_status_pill(f"Immutable ({attempt_cnt} attempts)", kind="info") + " "
            if supersedes:
                pills += render_status_pill(f"Supersedes Q#{supersedes}", kind="info") + " "
            if dup_flag:
                pills += render_status_pill("Duplicate Warning", kind="error") + " "
            if rev_stat == "rejected":
                pills += render_status_pill("REJECTED", kind="error") + " "

            st.markdown(f'<div class="oa-pill-row" style="margin-bottom:8px;">{pills}</div>', unsafe_allow_html=True)

            st.markdown(
                render_question_card(
                    idx,
                    len(filtered_items[:25]),
                    item,
                    str(item["difficulty"]),
                    show_answer=True,
                    show_options=True,
                ),
                unsafe_allow_html=True,
            )

            # Metadata strip
            style_note = (
                f" · Style Example IDs (tone only): `{', '.join(f'Q#{s}' for s in style_ids)}`"
                if style_ids
                else " · Style Example IDs: `None`"
            )
            st.caption(
                f"Quiz #{item['quiz_id']} · Q#{qid} · Generator: `{item.get('generator_model') or 'n/a'}` · "
                f"Prompt: `{item.get('prompt_version', 'v1')}`{style_note}"
            )

            misc_list = list(item.get("misconceptions") or [])
            if misc_list:
                misc_pills = " ".join(
                    render_status_pill(
                        f"{m['option_key']}: {m['misconception_label']}"
                        + (" ✓" if m.get("verified") else ""),
                        kind="amber" if (m.get("verified") and m.get("misconception_label") != "unclassified") else "slate",
                    )
                    for m in misc_list
                )
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:6px;">{misc_pills}</div>',
                    unsafe_allow_html=True,
                )

            # Two-column inspection: Evidence Receipt on left, Independent Quality Audit on right
            ev_col, aud_col = st.columns([1.2, 1.0], gap="large")
            with ev_col:
                st.markdown("**Source Evidence Receipt**")
                if not ev_list:
                    st.markdown(
                        render_alert(
                            "warn",
                            "Evidence Missing",
                            "No Course Brain chunk is attached to this question.",
                        ),
                        unsafe_allow_html=True,
                    )
                else:
                    ev0 = ev_list[0]
                    chunk_text = str(ev0.get("chunk_content") or "")
                    quote_text = str(ev0.get("evidence_quote") or "")
                    span = find_highlight_span(chunk_text, quote_text)
                    hl_s, hl_e = span if span else (None, None)
                    locator = str(ev0.get("receipt_locator") or ev0.get("chunk_locator") or "")
                    fname = str(ev0.get("original_filename") or "")
                    archived = str(ev0.get("ingestion_status") or "") == "archived"

                    st.markdown(
                        render_highlighted_excerpt(
                            chunk_text,
                            quote_text,
                            highlight_start=hl_s,
                            highlight_end=hl_e,
                            source_label=f"Chunk #{ev0['chunk_id']} · {fname} ({locator})",
                            archived=archived,
                        ),
                        unsafe_allow_html=True,
                    )
                    if ev0.get("support_explanation"):
                        st.caption(f"Support Link: {ev0['support_explanation']}")
                    native_cits = list(ev0.get("provider_citations") or [])
                    if native_cits:
                        st.caption(f"Provider Native Citations ({len(native_cits)}): {native_cits[0].get('value', '')}")
                    else:
                        st.caption("Provider Native Citations: None returned by endpoint (app chunk verification is authoritative).")

                    with st.expander(f"Open Source · {fname} ({locator})", expanded=False):
                        st.caption(
                            f"Document #{ev0['document_id']} · Chunk #{ev0['chunk_id']} · Status: `{ev0['ingestion_status']}`"
                        )
                        st.text(chunk_text)
                        st.button(
                            "Open in Course Brain Document Library →",
                            key=f"rcpt_open_src_{qid}",
                            on_click=_open_course_brain_source,
                            args=(int(ev0["document_id"]),),
                        )

            with aud_col:
                st.markdown("**Independent Quality Audit**")
                st.markdown(render_audit_score_card(latest_audit), unsafe_allow_html=True)
                if latest_audit:
                    findings = list(latest_audit.get("findings") or [])
                    if findings:
                        for fmsg in findings[:5]:
                            st.caption(f"• {fmsg}")
                    if latest_audit.get("suggested_repair"):
                        st.caption(f"Suggested Repair: {latest_audit['suggested_repair']}")
                    dims = list(latest_audit.get("dimensions") or [])
                    if dims:
                        with st.expander("10-Dimension Audit Breakdown", expanded=False):
                            st.dataframe(
                                [
                                    {
                                        "dimension": d["label"],
                                        "score": f"{float(d['score']):.1f}/10",
                                        "weight": f"{float(d['weight']):.0f}%",
                                        "status": "PASS" if d.get("passed") else "FLAG",
                                        "note": d.get("note", ""),
                                    }
                                    for d in dims
                                ],
                                width="stretch",
                                hide_index=True,
                            )

            # Action Bar: Approve | Edit then approve | Request one rewrite | Reject
            b1, b2, b3, b4 = st.columns([0.95, 1.25, 1.35, 0.75], gap="small")
            with b1:
                already_approved = rev_stat == "approved"
                if st.button(
                    "Approved ✓" if already_approved else "Approve",
                    key=f"rcpt_app_{qid}",
                    type="primary" if not already_approved else "secondary",
                    width="stretch",
                    disabled=already_approved or wf_stat == "published",
                ):
                    try:
                        db.approve_question(qid, actor="faculty")
                        st.session_state["_receipts_flash_ok"] = f"Question Q#{qid} explicitly approved."
                        st.rerun()
                    except ValueError as exc:
                        st.session_state["_receipts_flash_err"] = str(exc)
                        st.rerun()
            with b2:
                edit_open_key = f"rcpt_edit_open_{qid}"
                if st.button(
                    "Close Editor" if st.session_state.get(edit_open_key) else "Edit & Approve",
                    key=f"rcpt_edit_tog_{qid}",
                    width="stretch",
                ):
                    st.session_state[edit_open_key] = not bool(st.session_state.get(edit_open_key, False))
                    st.rerun()
            with b3:
                rewrite_disabled = repair_cnt >= 1 or wf_stat == "published" or len(ev_list) == 0
                rewrite_lbl = (
                    "Rewrite Used (1/1)"
                    if repair_cnt >= 1
                    else ("No Evidence Chunk" if len(ev_list) == 0 else "Request Rewrite")
                )
                if st.button(
                    rewrite_lbl,
                    key=f"rcpt_rw_{qid}",
                    width="stretch",
                    disabled=rewrite_disabled,
                ):
                    try:
                        with st.spinner(f"Running controlled 1-pass rewrite & audit for Q#{qid}..."):
                            rw_res = rewrite_candidate_once(qid, force_mock=force_mock)
                        st.session_state["_receipts_flash_ok"] = (
                            f"Rewrote Q#{qid} cleanly (`{rw_res['evidence_status']}`, score {rw_res['quality_score']:.1f}/100, verdict {rw_res['audit_verdict']})."
                        )
                        st.rerun()
                    except (ValueError, Exception) as exc:
                        st.session_state["_receipts_flash_err"] = config.redact_secret(str(exc))
                        st.rerun()
            with b4:
                is_rej = rev_stat == "rejected"
                if st.button(
                    "Rejected" if is_rej else "Reject",
                    key=f"rcpt_rej_{qid}",
                    width="stretch",
                    disabled=is_rej or wf_stat == "published",
                ):
                    db.reject_question(qid, reason="Rejected during faculty receipt inspection", actor="faculty")
                    st.session_state["_receipts_flash_ok"] = f"Marked Q#{qid} as Rejected."
                    st.rerun()

            if st.session_state.get(f"rcpt_edit_open_{qid}", False):
                is_imm = wf_stat != "draft" or attempt_cnt > 0
                with st.form(key=f"rcpt_edit_form_{qid}"):
                    if is_imm:
                        st.caption(
                            "Published/attempted question: saving creates a NEW versioned record without modifying past attempts."
                        )
                    e_q = st.text_area("Question Stem", value=str(item["question_text"]), height=72)
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        e_a = st.text_input("Option A", value=str(item["option_a"]))
                        e_c = st.text_input("Option C", value=str(item["option_c"]))
                    with ec2:
                        e_b = st.text_input("Option B", value=str(item["option_b"]))
                        e_d = st.text_input("Option D", value=str(item["option_d"]))
                    ek1, ek2 = st.columns([0.6, 1.8])
                    with ek1:
                        e_key = st.selectbox(
                            "Correct Option",
                            options=["A", "B", "C", "D"],
                            index=["A", "B", "C", "D"].index(str(item["correct_option"]).upper()),
                        )
                    with ek2:
                        e_exp = st.text_input("Explanation", value=str(item["explanation"]))

                    cur_quote = str(ev_list[0]["evidence_quote"]) if ev_list else ""
                    cur_cid = int(ev_list[0]["chunk_id"]) if ev_list else None
                    e_quote = st.text_input(
                        "Verbatim Evidence Quote (must match cited chunk excerpt)",
                        value=cur_quote,
                    )

                    existing_misc_by_opt = {str(m["option_key"]).upper(): m for m in list(item.get("misconceptions") or [])}
                    edited_misc_inputs: list[dict[str, Any]] = []
                    with st.expander("Edit Distractor Misconception Labels (3 Wrong Options)", expanded=False):
                        from schemas import CANONICAL_MISCONCEPTION_LABELS

                        for opt_l in ("A", "B", "C", "D"):
                            if opt_l == e_key:
                                continue
                            cur_m = existing_misc_by_opt.get(opt_l, {})
                            cur_lbl = str(cur_m.get("misconception_label") or "unclassified")
                            mc1, mc2, mc3 = st.columns([0.9, 1.1, 1.1])
                            with mc1:
                                m_lbl = st.text_input(
                                    f"Option {opt_l} Label (or `unclassified`)",
                                    value=cur_lbl,
                                    key=f"rcpt_m_lbl_{qid}_{opt_l}",
                                    help=f"Suggested: {', '.join(CANONICAL_MISCONCEPTION_LABELS[:6])}",
                                )
                            with mc2:
                                m_desc = st.text_input(
                                    f"Option {opt_l} Why Tempting",
                                    value=str(cur_m.get("description") or ""),
                                    key=f"rcpt_m_desc_{qid}_{opt_l}",
                                )
                            with mc3:
                                m_corr = st.text_input(
                                    f"Option {opt_l} Correction",
                                    value=str(cur_m.get("corrective_explanation") or ""),
                                    key=f"rcpt_m_corr_{qid}_{opt_l}",
                                )
                            edited_misc_inputs.append(
                                {
                                    "opt": opt_l,
                                    "label": m_lbl,
                                    "desc": m_desc,
                                    "corr": m_corr,
                                    "chunk_id": cur_cid,
                                    "quote": e_quote,
                                }
                            )

                    s1, s2 = st.columns(2)
                    save_only = s1.form_submit_button("Save Draft Revision", width="stretch")
                    save_approve = s2.form_submit_button("Save, Verify & Approve", type="primary", width="stretch")

                    if save_only or save_approve:
                        try:
                            res_ed = db.edit_question_versioned(
                                qid,
                                question_text=e_q,
                                option_a=e_a,
                                option_b=e_b,
                                option_c=e_c,
                                option_d=e_d,
                                correct_option=e_key,
                                explanation=e_exp,
                                evidence_quote=e_quote if cur_cid is not None else None,
                                chunk_id=cur_cid,
                                approve_after=bool(save_approve),
                                actor="faculty",
                            )
                            clean_misc_rows: list[dict[str, Any]] = []
                            for em in edited_misc_inputs:
                                norm_l = " ".join(str(em["label"] or "").strip().lower().split())
                                if not norm_l or norm_l in ("none", "na", "n/a", "unclassified"):
                                    clean_misc_rows.append(
                                        {
                                            "option_key": em["opt"],
                                            "misconception_label": "unclassified",
                                            "description": "",
                                            "corrective_explanation": "",
                                            "verified": False,
                                            "source": "unclassified",
                                        }
                                    )
                                else:
                                    desc_val = str(em["desc"] or "").strip() or (
                                        f"Students choosing option {em['opt']} may hold '{norm_l}' reasoning."
                                    )
                                    corr_val = str(em["corr"] or "").strip() or str(e_exp or "Review the verified rule.")
                                    clean_misc_rows.append(
                                        {
                                            "option_key": em["opt"],
                                            "misconception_label": norm_l,
                                            "description": desc_val[:300],
                                            "corrective_explanation": corr_val[:400],
                                            "supporting_chunk_id": em["chunk_id"],
                                            "evidence_quote": str(em["quote"] or "")[:260],
                                            "verified": True,
                                            "source": "faculty",
                                        }
                                    )
                            if clean_misc_rows:
                                db.save_question_misconceptions(int(res_ed["question_id"]), clean_misc_rows)
                            st.session_state[f"rcpt_edit_open_{qid}"] = False
                            st.session_state["_receipts_flash_ok"] = (
                                f"Edit saved (`{res_ed['action']}` -> Q#{res_ed['question_id']}, receipt `{res_ed['evidence_status']}`)."
                            )
                            st.rerun()
                        except (ValidationError, ValueError, sqlite3.Error) as exc:
                            st.error(config.redact_secret(str(exc)))

    with st.expander("Provenance & Audit Trail Events (`question_receipt_events`)", expanded=False):
        events = db.get_receipt_events(quiz_id=selected_quiz_id, limit=80)
        if events:
            st.dataframe(
                [
                    {
                        "event_id": ev["event_id"],
                        "time": ev["created_at_local"],
                        "quiz_id": ev["quiz_id"],
                        "question_id": ev["question_id"],
                        "event": ev["event_type"],
                        "actor": ev["actor"],
                        "detail": ev["detail_json"][:140],
                    }
                    for ev in events
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("No receipt lifecycle events logged yet.")
