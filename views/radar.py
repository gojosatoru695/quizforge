"""Faculty Workspace 3G — Misconception Radar, Reteach Quiz Composer & Insight Report."""

from __future__ import annotations

import html
import re
import sqlite3
from typing import Any

import streamlit as st

import config
import db
from seed_db import seed_database
from services.misconception_service import (
    build_faculty_insight_report_markdown,
    build_reteach_quiz_draft,
)
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "cohort"


def _open_receipts_for_draft(draft_quiz_id: int) -> None:
    st.session_state["builder_mode"] = "Receipts & Approval"
    st.session_state["_prev_builder_mode"] = "Receipts & Approval"
    st.session_state["create_studio_subtab"] = "Receipts & Approval"
    st.session_state["receipts_selected_quiz_id"] = int(draft_quiz_id)
    st.session_state["_rcpt_apply_preselect"] = True
    st.session_state["active_workspace"] = "Create Quiz"
    st.session_state["workspace"] = "Create Quiz"


def _go_to_create() -> None:
    st.session_state["active_workspace"] = "Create Quiz"
    st.session_state["workspace"] = "Create Quiz"


def _seed_from_radar() -> None:
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Sample cohort ready: {counts['quizzes']} quizzes, "
            f"{counts['questions']} questions, {counts['attempts']} attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = config.redact_secret(str(exc))


def render() -> None:
    """Render Faculty Workspace 3G — Aggregate Misconception Radar & Reteach Workflow."""
    min_thresh = config.get_radar_min_sample()
    st.markdown(
        render_page_header(
            title="Misconception Radar",
            subtitle=(
                "Cohort-level distractor misconception hotspots, confidence diagnostics, grounded reteach drafts, "
                "and faculty insight exports."
            ),
            eyebrow="FACULTY PORTAL · MISCONCEPTION DNA",
            pills_html=(
                render_status_pill("COHORT AGGREGATE ONLY", kind="valid")
                + " "
                + render_status_pill(f"MIN SAMPLE >= {min_thresh}", kind="info")
            ),
        ),
        unsafe_allow_html=True,
    )

    flash_ok = st.session_state.pop("_radar_flash_ok", None)
    if flash_ok:
        st.markdown(render_alert("valid", "Reteach Draft Created", str(flash_ok)), unsafe_allow_html=True)
    flash_err = st.session_state.pop("_radar_flash_err", None)
    if flash_err:
        st.markdown(render_alert("error", "Reteach Draft Failed", str(flash_err)), unsafe_allow_html=True)

    try:
        all_quizzes = db.get_all_quizzes()
        all_attempts = db.get_all_attempts()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Radar Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not all_attempts:
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Cohort Attempts", "0", hint=f"Min {min_thresh} needed", accent="indigo"),
                    render_kpi_card("Verified Patterns", "0", accent="amber"),
                    render_kpi_card("Wrong Responses", "0", accent="rose"),
                    render_kpi_card("Pending Review", "0", accent="slate"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "Not Enough Attempts Yet",
                    f"Misconception Radar requires completed quiz attempts (minimum sample threshold: {min_thresh}). "
                    "Seed the fictional 30-student demo cohort or have students submit quizzes first.",
                ),
                unsafe_allow_html=True,
            )
            e1, e2 = st.columns(2, gap="medium")
            with e1:
                st.button(
                    "Load Sample Cohort (~30 Fictional Students)",
                    key="radar_empty_seed_btn",
                    type="primary",
                    width="stretch",
                    on_click=_seed_from_radar,
                )
            with e2:
                st.button(
                    "Go to Create Quiz",
                    key="radar_empty_create_btn",
                    width="stretch",
                    on_click=_go_to_create,
                )
        return

    subjects = ["All subjects"] + sorted({str(q["subject"]) for q in all_quizzes})
    with st.container(border=True):
        fc1, fc2, fc3, fc4 = st.columns([1.0, 1.0, 1.0, 1.15], gap="medium")
        with fc1:
            subj_filter = st.selectbox("Subject", options=subjects, key="radar_subject_filter")
        scoped_quizzes = [
            q for q in all_quizzes if subj_filter == "All subjects" or q["subject"] == subj_filter
        ]
        topics = ["All topics"] + sorted({str(q["topic"]) for q in scoped_quizzes})
        with fc2:
            if st.session_state.get("radar_topic_filter") not in topics:
                st.session_state["radar_topic_filter"] = "All topics"
            topic_filter = st.selectbox("Topic", options=topics, key="radar_topic_filter")
        with fc3:
            concepts = ["All concepts"] + sorted(
                {
                    str(b.get("concept") or b.get("topic") or "")
                    for b in db.get_question_bank(subject="" if subj_filter == "All subjects" else subj_filter)
                    if str(b.get("concept") or b.get("topic") or "").strip()
                }
            )
            if st.session_state.get("radar_concept_filter") not in concepts:
                st.session_state["radar_concept_filter"] = "All concepts"
            concept_filter = st.selectbox("Concept", options=concepts, key="radar_concept_filter")
        with fc4:
            origin_label = st.selectbox(
                "Sample Source",
                options=["All Attempts (Seeded + Live)", "Live Demo Only", "Seeded Demo Cohort Only"],
                key="radar_origin_filter",
            )
        origin_map = {
            "All Attempts (Seeded + Live)": "all",
            "Live Demo Only": "live_demo",
            "Seeded Demo Cohort Only": "seeded_demo",
        }
        origin_val = origin_map[origin_label]

    radar = db.get_misconception_radar_data(
        subject=subj_filter,
        topic=topic_filter,
        concept=concept_filter,
        origin_filter=origin_val,
        min_sample=min_thresh,
    )

    cohort_n = int(radar["cohort_attempts"])
    seeded_n = int(radar["seeded_attempts"])
    live_n = int(radar["live_attempts"])
    meets = bool(radar["meets_sample_threshold"])
    patterns = list(radar["misconception_patterns"])

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card(
                    "Cohort Attempts",
                    str(cohort_n),
                    hint=f"Seeded: {seeded_n} · Live: {live_n}",
                    accent="indigo",
                ),
                render_kpi_card(
                    "Verified Misconception Patterns",
                    str(len(patterns)),
                    hint=f"{radar['verified_misconception_hits']} verified distractor hit(s)",
                    accent="amber",
                ),
                render_kpi_card(
                    "Wrong Responses Analyzed",
                    str(radar["wrong_responses_total"]),
                    hint=f"Likely Misconception: {radar['error_class_counts'].get('likely_misconception', 0)}",
                    accent="rose",
                ),
                render_kpi_card(
                    "Pending Receipts Review",
                    str(radar["pending_review_count"]),
                    hint="Awaiting faculty approval",
                    accent="mint" if radar["pending_review_count"] == 0 else "warn",
                ),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    if not meets:
        st.markdown(
            render_alert(
                "warn",
                "Not Enough Attempts Yet",
                f"Only **{cohort_n}** attempt(s) match the current filter (minimum required threshold: **{min_thresh}**). "
                "Raw counts are listed for transparency, while percentage shares and trend deltas remain withheld to prevent overinterpreting small samples.",
            ),
            unsafe_allow_html=True,
        )
    else:
        st.caption(
            f"Showing verified misconception signals across **{cohort_n}** attempts "
            f"(Seeded demo cohort: **{seeded_n}** · Live interactions: **{live_n}**). "
            "Individual student identities and unverified distractors are excluded."
        )

    # Top Actions Row: Faculty Insight Report Download & Quick Link to Latest Reteach Draft
    top_act1, top_act2 = st.columns([1.2, 1.0], gap="medium", vertical_alignment="center")
    with top_act1:
        insight_snap = db.get_faculty_insight_snapshot(
            subject=None if subj_filter == "All subjects" else subj_filter,
            origin_filter=origin_val,
        )
        insight_md = build_faculty_insight_report_markdown(insight_snap)
        st.download_button(
            "Download Faculty Insight Report (.md)",
            data=insight_md,
            file_name=f"faculty_insight_report_{_slugify(subj_filter)}.md",
            mime="text/markdown",
            type="primary",
            key="radar_download_insight_btn",
            width="stretch",
        )
    with top_act2:
        pending_draft_id = st.session_state.get("radar_last_reteach_draft_id")
        if pending_draft_id is not None:
            st.button(
                f"Open Reteach Draft #{pending_draft_id} in Receipts →",
                key="radar_open_last_draft_btn",
                width="stretch",
                on_click=_open_receipts_for_draft,
                args=(int(pending_draft_id),),
            )
        else:
            st.caption("Insight report includes hardest concepts, dominant errors, review queue & reteach plan.")

    st.divider()
    st.markdown("### Ranked Distractor Misconception Patterns")
    if not patterns:
        st.markdown(
            render_alert(
                "info",
                "No Verified Misconceptions Triggered Under Filter",
                "Students have not selected distractors mapped to verified misconceptions in this scope (or items remain `unclassified`).",
            ),
            unsafe_allow_html=True,
        )
    else:
        if meets:
            chart_rows = [
                {
                    "Misconception Pattern": p["misconception_label"],
                    "Attempts Affected (%)": float(p["attempts_affected_pct"] or 0.0),
                    "Selections": int(p["selection_count"]),
                }
                for p in patterns[:8]
            ]
            st.dataframe(
                chart_rows,
                width="stretch",
                hide_index=True,
                column_config={
                    "Misconception Pattern": st.column_config.TextColumn("Misconception Pattern"),
                    "Attempts Affected (%)": st.column_config.ProgressColumn(
                        "% Attempts Affected", min_value=0.0, max_value=100.0, format="%.1f%%"
                    ),
                    "Selections": st.column_config.NumberColumn("Distractor Hits", width="small"),
                },
            )

        for idx, pat in enumerate(patterns, start=1):
            label = str(pat["misconception_label"])
            att_cnt = int(pat["attempts_affected"])
            sel_cnt = int(pat["selection_count"])
            pct_val = pat.get("attempts_affected_pct")
            trend = pat.get("trend_delta_pct")
            conf = pat["confidence"]

            with st.container(border=True):
                share_pill = (
                    render_status_pill(f"{pct_val:.1f}% of cohort ({att_cnt} attempts)", kind="error")
                    if (meets and pct_val is not None)
                    else render_status_pill(f"{att_cnt} attempt(s) · below threshold", kind="warn")
                )
                trend_pill = ""
                if meets and trend is not None:
                    t_kind = "error" if trend > 0 else ("valid" if trend < 0 else "info")
                    trend_pill = " " + render_status_pill(f"Trend: {trend:+.1f}% vs early", kind=t_kind)
                conf_pill = render_status_pill(
                    f"Conf · Sure:{conf['sure']} Certain:{conf['certain']} Guess:{conf['guess']}",
                    kind="info",
                )
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:8px;">'
                    f'{render_status_pill(f"#{idx} {label}", kind="amber")} '
                    f"{share_pill}{trend_pill} {conf_pill}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"**Recommended Reteach Focus:** {html.escape(pat['recommended_reteach_topic'])} "
                    f"({sel_cnt} distractor selection(s))"
                )
                if pat.get("sample_description"):
                    st.caption(f"Why students pick this: {pat['sample_description']}")
                if pat.get("sample_correction"):
                    st.caption(f"Reteach correction: {pat['sample_correction']}")
                if pat.get("linked_passage"):
                    lp = pat["linked_passage"]
                    loc = f" ({lp['source_locator']})" if lp.get("source_locator") else ""
                    st.caption(
                        f"Course Passage [`Chunk #{lp['chunk_id']}` · **{lp['original_filename']}**{loc}]: "
                        f"\"{lp['quote'][:190]}\""
                    )

                with st.expander(f"Affected Questions & Distractors ({len(pat['affected_questions'])})", expanded=False):
                    for aq in pat["affected_questions"][:6]:
                        st.markdown(
                            f"- **Q#{aq['question_id']}** (`{aq['quiz_code']}` · {aq['subject']} / {aq['topic']}) — "
                            f"**Option {aq['option_key']}** selected **{aq['hits']}x**: `{aq['option_text'][:95]}`"
                        )

    st.divider()
    st.markdown("### Create Reteach Quiz (Draft -> Receipts Approval)")
    st.caption(
        "Prioritizes already-approved Question Bank items matching the misconception gap, generates grounded drafts "
        "for uncovered areas via Course Brain, and saves a non-published draft into Receipts for Faculty approval."
    )
    reteach_suggestions = list(radar.get("recommended_reteach_topics") or [])
    default_subj = (
        reteach_suggestions[0]["subject"]
        if (subj_filter == "All subjects" and reteach_suggestions)
        else (subj_filter if subj_filter != "All subjects" else "Operating Systems")
    )
    default_topic = (
        reteach_suggestions[0]["topic"]
        if reteach_suggestions
        else (topic_filter if topic_filter != "All topics" else "Processes & Threads")
    )
    default_miscs = [p["misconception_label"] for p in patterns[:2]]

    with st.container(border=True):
        r1, r2, r3, r4 = st.columns([1.15, 1.35, 0.75, 0.75], gap="medium")
        subj_opts = [s for s in subjects if s != "All subjects"] or ["Operating Systems"]
        with r1:
            if st.session_state.get("radar_rt_subj") not in subj_opts:
                st.session_state["radar_rt_subj"] = default_subj if default_subj in subj_opts else subj_opts[0]
            rt_subject = st.selectbox("Target Subject", options=subj_opts, key="radar_rt_subj")
        with r2:
            rt_topic = st.text_input(
                "Target Concept / Reteach Topic",
                value=default_topic,
                key="radar_rt_topic",
            )
        with r3:
            rt_diff = st.selectbox("Difficulty", options=["Easy", "Medium"], index=1, key="radar_rt_diff")
        with r4:
            rt_count = st.slider("Questions", min_value=5, max_value=10, value=5, key="radar_rt_count")

        force_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))
        if st.button(
            "Create Reteach Quiz Draft → Send to Receipts",
            key="radar_create_reteach_btn",
            type="primary",
            width="stretch",
        ):
            try:
                with st.spinner("Selecting approved bank items & generating grounded reteach draft..."):
                    draft_res = build_reteach_quiz_draft(
                        subject=rt_subject,
                        target_topic=rt_topic,
                        target_misconceptions=default_miscs,
                        difficulty=rt_diff,
                        num_questions=int(rt_count),
                        force_mock=force_mock,
                    )
                draft_qid = int(draft_res["draft_quiz_id"])
                st.session_state["radar_last_reteach_draft_id"] = draft_qid
                st.session_state["_radar_flash_ok"] = str(draft_res["notice"])
                _open_receipts_for_draft(draft_qid)
                st.rerun()
            except Exception as exc:
                st.session_state["_radar_flash_err"] = config.redact_secret(str(exc))
                st.rerun()

    st.divider()
    st.markdown("### Diagnostic Signal Distribution Across Cohort")
    sig_counts = dict(radar["error_class_counts"])
    st.caption(
        f"Understood: **{sig_counts.get('understood', 0)}** · "
        f"Possible Lucky Guess: **{sig_counts.get('possible_lucky_guess', 0)}** · "
        f"Likely Misconception: **{sig_counts.get('likely_misconception', 0)}** · "
        f"Possible Knowledge Gap: **{sig_counts.get('knowledge_gap', 0)}** · "
        f"Possible Careless Slip: **{sig_counts.get('careless_slip', 0)}** · "
        f"Unclassified / Skipped: **{sig_counts.get('unclassified', 0)}**"
    )
