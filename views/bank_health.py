"""Faculty Bank Health & Self-Healing Queue (rendered inside Question Bank without duplicate nav)."""

from __future__ import annotations

import html
import sqlite3
from typing import Any

import streamlit as st

import config
import db
from pydantic import ValidationError
from schemas import friendly_errors
from services.item_health_service import (
    approve_repair_proposal,
    generate_repair_proposal,
    recompute_all_item_stats,
    resolve_proposal_non_approved,
)
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_status_pill,
)

HEALTH_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("flagged_action", "Flagged Issues (Needs Inspection)"),
    ("all", "All Bank Questions"),
    ("healthy", "Healthy"),
    ("needs_more_data", "Needs More Data"),
    ("dead_distractor", "Dead Distractor"),
    ("possible_key_issue", "Possible Key Issue (Review Required)"),
    ("difficulty_mismatch", "Declared vs Observed Difficulty Mismatch"),
    ("possible_duplicate", "Possible Duplicate"),
    ("weak_evidence", "Weak / Missing Evidence"),
    ("low_audit_score", "Low Auditor Quality Score"),
)


def _flag_kind(flag: str) -> str:
    if flag == "healthy":
        return "valid"
    if flag == "needs_more_data":
        return "slate"
    if flag in ("possible_key_issue", "possible_duplicate"):
        return "error"
    return "warn"


def render_bank_health_panel() -> None:
    """Render empirical item health analytics, side-by-side repair proposals, and approval gate."""
    min_s = config.get_item_health_min_sample()
    disc_s = config.get_item_disc_min_sample()

    st.markdown(
        render_alert(
            "info",
            "Self-Healing Bank Guardrails (Safe Versioning)",
            f"Statistical flags wait until **>= {min_s}** responses (discrimination & mis-key caution wait until "
            f"**>= {disc_s}** responses with score variance). Approved revisions ALWAYS create an immutable new version "
            "and never mutate existing student attempts or auto-flip answer keys.",
        ),
        unsafe_allow_html=True,
    )

    flash_ok = st.session_state.pop("_bh_flash_ok", None)
    if flash_ok:
        st.markdown(render_alert("valid", "Self-Healing Action Completed", str(flash_ok)), unsafe_allow_html=True)
    flash_err = st.session_state.pop("_bh_flash_err", None)
    if flash_err:
        st.markdown(render_alert("error", "Self-Healing Error", str(flash_err)), unsafe_allow_html=True)

    # Recompute stats automatically once per Bank Health render or on explicit refresh
    try:
        if not st.session_state.get("_bh_stats_initialized"):
            recompute_all_item_stats()
            st.session_state["_bh_stats_initialized"] = True
        all_items = db.get_all_question_item_stats()
        pending_props = db.list_repair_proposals(status="pending")
    except sqlite3.Error as exc:
        st.markdown(render_alert("error", "Bank Health Error", f"Database read failed: {exc}"), unsafe_allow_html=True)
        return

    if not all_items:
        st.markdown(
            render_alert("info", "Question Bank Is Empty", "Create or import questions before inspecting item health."),
            unsafe_allow_html=True,
        )
        return

    issue_flags = {
        "possible_duplicate",
        "dead_distractor",
        "possible_key_issue",
        "difficulty_mismatch",
        "weak_evidence",
        "low_audit_score",
    }
    healthy_cnt = sum(1 for r in all_items if "healthy" in (r.get("health_flags") or []))
    sparse_cnt = sum(1 for r in all_items if "needs_more_data" in (r.get("health_flags") or []))
    flagged_cnt = sum(
        1
        for r in all_items
        if any(f in issue_flags for f in (r.get("health_flags") or []))
        and str(r.get("faculty_resolution") or "open") not in ("snoozed", "false_positive", "resolved")
        and not bool(r.get("is_retired"))
    )

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Healthy Questions", str(healthy_cnt), accent="mint"),
                render_kpi_card("Needs More Data", str(sparse_cnt), hint=f"< {min_s} attempts", accent="slate"),
                render_kpi_card("Open Flagged Items", str(flagged_cnt), hint="Requires review/triage", accent="amber" if flagged_cnt else "mint"),
                render_kpi_card("Pending Proposals", str(len(pending_props)), hint="Awaiting Faculty Sign-Off", accent="indigo"),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    c_rec, c_filt1, c_filt2 = st.columns([0.9, 1.3, 1.0], gap="medium", vertical_alignment="bottom")
    with c_rec:
        if st.button("Recalculate Item Stats", key="bh_recompute_btn", width="stretch"):
            recompute_all_item_stats()
            st.session_state["_bh_flash_ok"] = "Recomputed empirical difficulty, discrimination, and metadata flags."
            st.rerun()
    with c_filt1:
        cat_keys = [k for k, _ in HEALTH_CATEGORIES]
        cat_labels = dict(HEALTH_CATEGORIES)
        selected_cat = st.selectbox(
            "Health Queue Filter",
            options=cat_keys,
            format_func=lambda k: cat_labels[k],
            key="bh_category_filter",
        )
    with c_filt2:
        subj_opts = ["All subjects"] + sorted({str(r["subject"]) for r in all_items})
        selected_subj = st.selectbox("Subject", options=subj_opts, key="bh_subj_filter")

    # 1. Pending Repair Proposals Queue (Side-by-Side Comparison & Approval)
    if pending_props:
        st.divider()
        st.markdown(f"### Pending Repair Proposals ({len(pending_props)})")
        for prop in pending_props:
            pid = int(prop["proposal_id"])
            src_qid = int(prop["source_question_id"])
            orig_row = next((x for x in all_items if int(x["question_id"]) == src_qid), {})
            with st.container(border=True):
                flag_pills = " ".join(
                    render_status_pill(str(fl).replace("_", " ").title(), kind=_flag_kind(str(fl)))
                    for fl in (prop.get("trigger_flags") or [])
                )
                aud_sc = prop.get("audit_score")
                aud_pill = (
                    render_status_pill(f"Proposed Audit: {float(aud_sc):.1f}/100 ({prop.get('audit_verdict') or 'revise'})", kind="valid" if (aud_sc and float(aud_sc) >= 75.0) else "warn")
                    if aud_sc is not None
                    else ""
                )
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:8px;">'
                    f'{render_status_pill(f"Proposal #{pid} for Q#{src_qid}", kind="live")} '
                    f'{render_status_pill(str(prop.get("repair_mode") or "RULE-BASED"), kind="info")} '
                    f"{aud_pill} {flag_pills}</div>",
                    unsafe_allow_html=True,
                )

                col_old, col_new = st.columns(2, gap="large")
                with col_old:
                    st.markdown("#### Current Published / Bank Question")
                    st.markdown(f"**Stem:** {html.escape(str(prop['orig_question_text']))}")
                    for opt in ("A", "B", "C", "D"):
                        mark = " ✓" if opt == str(prop["orig_correct_option"]).upper() else ""
                        st.caption(f"**{opt}{mark}:** {prop[f'orig_option_{opt.lower()}']}")
                    st.caption(f"**Explanation:** {prop['orig_explanation']}")
                    if orig_row:
                        d_cnts = orig_row.get("distractor_counts") or {}
                        st.caption(
                            f"Stats: `{orig_row.get('attempt_count', 0)}` attempts · "
                            f"Choices A:{d_cnts.get('A',0)} B:{d_cnts.get('B',0)} C:{d_cnts.get('C',0)} D:{d_cnts.get('D',0)} · "
                            f"Disc: `{orig_row.get('discrimination_estimate') if orig_row.get('discrimination_estimate') is not None else 'insufficient data'}`"
                        )
                    if prop.get("findings"):
                        with st.expander("Auditor Findings", expanded=False):
                            for fmsg in prop["findings"]:
                                st.caption(f"• {fmsg}")

                with col_new:
                    st.markdown("#### Proposed Revision (Editable)")
                    p_qt = st.text_area("Proposed Stem", value=str(prop["proposed_question_text"]), key=f"bh_pqt_{pid}", height=70)
                    pc1, pc2 = st.columns(2)
                    with pc1:
                        p_oa = st.text_input("Opt A", value=str(prop["proposed_option_a"]), key=f"bh_poa_{pid}")
                        p_oc = st.text_input("Opt C", value=str(prop["proposed_option_c"]), key=f"bh_poc_{pid}")
                    with pc2:
                        p_ob = st.text_input("Opt B", value=str(prop["proposed_option_b"]), key=f"bh_pob_{pid}")
                        p_od = st.text_input("Opt D", value=str(prop["proposed_option_d"]), key=f"bh_pod_{pid}")
                    pk1, pk2 = st.columns([0.65, 1.75])
                    with pk1:
                        opts_abcd = ["A", "B", "C", "D"]
                        p_key = st.selectbox(
                            "Answer Key",
                            options=opts_abcd,
                            index=opts_abcd.index(str(prop["proposed_correct_option"]).upper()),
                            key=f"bh_pkey_{pid}",
                        )
                    with pk2:
                        p_exp = st.text_input("Proposed Explanation", value=str(prop["proposed_explanation"]), key=f"bh_pexp_{pid}")
                    p_quote = st.text_input(
                        "Linked Evidence Quote (optional)",
                        value=str(prop.get("evidence_quote") or ""),
                        key=f"bh_pqte_{pid}",
                    )
                    retire_old = st.checkbox(
                        f"Retire Q#{src_qid} from future sessions (historical attempts stay intact)",
                        value=True,
                        key=f"bh_retire_{pid}",
                    )

                act1, act2, act3, act4 = st.columns([1.45, 0.75, 0.75, 1.05], gap="small")
                with act1:
                    if st.button("Approve & Clone", key=f"bh_app_{pid}", type="primary", width="stretch"):
                        try:
                            res_app = approve_repair_proposal(
                                pid,
                                edited_fields={
                                    "question_text": p_qt,
                                    "option_a": p_oa,
                                    "option_b": p_ob,
                                    "option_c": p_oc,
                                    "option_d": p_od,
                                    "correct_option": p_key,
                                    "explanation": p_exp,
                                    "evidence_quote": p_quote,
                                },
                                retire_original=bool(retire_old),
                            )
                            st.session_state["_bh_flash_ok"] = (
                                f"Approved Proposal #{pid} -> Created new version Q#{res_app['new_question_id']} "
                                f"({'retired old Q#' + str(src_qid) if res_app['retired_original'] else 'old Q#' + str(src_qid) + ' kept'}). "
                                "Existing student attempts still reference original unchanged."
                            )
                            st.rerun()
                        except (ValidationError, ValueError, sqlite3.Error) as exc:
                            msg = " • ".join(friendly_errors(exc)) if isinstance(exc, ValidationError) else str(exc)
                            st.session_state["_bh_flash_err"] = config.redact_secret(msg)
                            st.rerun()
                with act2:
                    if st.button("Reject", key=f"bh_rej_{pid}", width="stretch"):
                        resolve_proposal_non_approved(pid, action="reject", reviewer_note="Rejected by faculty")
                        st.session_state["_bh_flash_ok"] = f"Rejected Proposal #{pid}."
                        st.rerun()
                with act3:
                    if st.button("Snooze", key=f"bh_snz_{pid}", width="stretch"):
                        resolve_proposal_non_approved(pid, action="snooze", reviewer_note="Snoozed for later review")
                        st.session_state["_bh_flash_ok"] = f"Snoozed Proposal #{pid} & Q#{src_qid}."
                        st.rerun()
                with act4:
                    if st.button("False Positive", key=f"bh_fp_{pid}", width="stretch"):
                        resolve_proposal_non_approved(pid, action="false_positive", reviewer_note="Marked false positive")
                        st.session_state["_bh_flash_ok"] = f"Marked Proposal #{pid} / Q#{src_qid} as False Positive."
                        st.rerun()

    st.divider()
    st.markdown("### Empirical Item Health & Triage Queue")
    filtered_items: list[dict[str, Any]] = []
    for item in all_items:
        if selected_subj != "All subjects" and item["subject"] != selected_subj:
            continue
        flags = list(item.get("health_flags") or [])
        if selected_cat == "all":
            filtered_items.append(item)
        elif selected_cat == "flagged_action":
            if any(f in issue_flags for f in flags) and not bool(item.get("is_retired")):
                filtered_items.append(item)
        elif selected_cat in flags:
            filtered_items.append(item)

    if not filtered_items:
        st.markdown(
            render_alert("valid", "No Matching Items in Queue", "Try switching the Health Queue or Subject filter above."),
            unsafe_allow_html=True,
        )
        return

    force_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))
    for item in filtered_items[:25]:
        qid = int(item["question_id"])
        flags = list(item.get("health_flags") or [])
        att_cnt = int(item.get("attempt_count") or 0)
        corr_cnt = int(item.get("correct_count") or 0)
        emp_diff = item.get("empirical_difficulty")
        disc_est = item.get("discrimination_estimate")
        d_cnts = item.get("distractor_counts") or {}
        res_state = str(item.get("faculty_resolution") or "open")
        retired = bool(item.get("is_retired"))

        with st.container(border=True):
            pills = " ".join(render_status_pill(f.replace("_", " ").title(), kind=_flag_kind(f)) for f in flags)
            if retired:
                pills += " " + render_status_pill("RETIRED FROM FUTURE PICKERS", kind="slate")
            elif res_state != "open":
                pills += " " + render_status_pill(f"Triage: {res_state.replace('_', ' ').title()}", kind="info")
            st.markdown(f'<div class="oa-pill-row" style="margin-bottom:6px;">{pills}</div>', unsafe_allow_html=True)

            st.markdown(
                f"**Q#{qid}** (`{item['quiz_code']}` · {item['subject']} — {item['topic']} · Declared: `{item['difficulty']}`)  \n"
                f"{html.escape(str(item['question_text']))}"
            )
            emp_txt = f"{float(emp_diff):.2f} ({corr_cnt}/{att_cnt} correct)" if emp_diff is not None else f"needs more data ({att_cnt}/{min_s})"
            disc_txt = f"{float(disc_est):.2f}" if disc_est is not None else "insufficient data"
            st.caption(
                f"Observed Difficulty (proportion incorrect): **{emp_txt}** · Discrimination (`r_pb`): **{disc_txt}** · "
                f"Distractor Choices — A:{d_cnts.get('A',0)} · B:{d_cnts.get('B',0)} · C:{d_cnts.get('C',0)} · D:{d_cnts.get('D',0)} · Key: `{item['correct_option']}`"
            )
            if item.get("dead_distractors"):
                st.caption(f"Dead distractor(s): {', '.join(item['dead_distractors'])}")
            if item.get("suspected_miskey"):
                st.markdown(
                    render_alert(
                        "error",
                        "Possible Key Issue — Human Inspection Required",
                        "High-scoring learners selected a single wrong option more often than the stored key with negative discrimination. "
                        "Keys NEVER auto-change—review carefully before approving a revision.",
                    ),
                    unsafe_allow_html=True,
                )

            tb1, tb2, tb3 = st.columns([1.45, 0.75, 0.95], gap="small")
            with tb1:
                if st.button("Draft Non-Destructive Repair", key=f"bh_gen_prop_{qid}", width="stretch", disabled=retired):
                    try:
                        prop_res = generate_repair_proposal(qid, force_mock=force_mock)
                        st.session_state["_bh_flash_ok"] = f"Drafted Repair Proposal #{prop_res['proposal_id']} for Q#{qid} above."
                        st.rerun()
                    except Exception as exc:
                        st.session_state["_bh_flash_err"] = config.redact_secret(str(exc))
                        st.rerun()
            with tb2:
                if st.button("Snooze", key=f"bh_qsnz_{qid}", width="stretch", disabled=(res_state == "snoozed")):
                    db.set_item_health_resolution(qid, "snoozed", note="Snoozed from triage queue")
                    st.rerun()
            with tb3:
                if st.button("False Positive", key=f"bh_qfp_{qid}", width="stretch", disabled=(res_state == "false_positive")):
                    db.set_item_health_resolution(qid, "false_positive", note="Marked false positive by faculty")
                    st.rerun()
