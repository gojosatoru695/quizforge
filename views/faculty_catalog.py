"""Faculty Workspaces 3A, 3C, 3D, and 3E (`Overview`, `Question Bank`, `My Quizzes`, `Assignments`)."""

from __future__ import annotations

from collections.abc import Callable
import html
import json
import sqlite3
from typing import Any
from uuid import uuid4

import streamlit as st

import db
from seed_db import seed_database
from pydantic import ValidationError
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
from views.faculty_builder import add_question_to_draft


def _nav_faculty(workspace: str) -> None:
    st.session_state["active_workspace"] = workspace
    st.session_state["workspace"] = workspace


def _open_student_preview(quiz_id: int | None = None) -> None:
    st.session_state["faculty_preview_mode"] = True
    st.session_state["active_role"] = "student"
    if quiz_id is not None:
        st.session_state["active_workspace"] = "My Assessments"
        st.session_state["workspace"] = "My Assessments"
        st.session_state["student_active_quiz_id"] = int(quiz_id)
        st.session_state["active_quiz_id"] = int(quiz_id)
        st.session_state["student_stage"] = "instructions"
    else:
        st.session_state["active_workspace"] = "Home"
        st.session_state["workspace"] = "Home"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex


def _seed_from_faculty() -> None:
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Seeded {counts['quizzes']} quizzes, {counts['questions']} questions, "
            f"{counts['attempts']} fictional student attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = str(exc)


def render_overview() -> None:
    """3A. Faculty Overview dashboard powered strictly by live SQLite aggregates."""
    st.markdown(
        render_page_header(
            title="Faculty Overview",
            subtitle="Monitor published quizzes, student participation, and subject-level assessment metrics.",
            eyebrow="FACULTY PORTAL · OVERVIEW",
            pills_html=render_status_pill("SQLITE LIVE DATA", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    try:
        stats = db.get_dashboard_stats()
        quizzes = db.get_all_quizzes()
        attempts = db.get_all_attempts()
        subj_perf = db.get_subject_performance()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Dashboard Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Total Quizzes", str(stats["quizzes_created"]), accent="indigo"),
                render_kpi_card("Total Questions", str(stats["total_questions"]), accent="live"),
                render_kpi_card("Total Student Attempts", str(stats["total_attempts"]), accent="amber"),
                render_kpi_card(
                    "Average Student Score",
                    f"{stats['avg_percentage']:.1f}%",
                    hint=f"Best Subject: {stats['best_subject']}" if stats["total_attempts"] else "No attempts yet",
                    accent="mint",
                ),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    first_qid = int(quizzes[0]["quiz_id"]) if quizzes else None
    a1, a2, a3 = st.columns([1.2, 1.2, 0.9], gap="medium")
    with a1:
        st.button(
            "Quick Create Quiz",
            key="fac_ov_create_btn",
            type="primary",
            width="stretch",
            on_click=_nav_faculty,
            args=("Create Quiz",),
        )
    with a2:
        st.button(
            "Open Student Preview",
            key="fac_ov_preview_btn",
            width="stretch",
            on_click=_open_student_preview,
            args=(first_qid,),
        )
    with a3:
        st.button(
            "Seed Sample Data",
            key="fac_ov_seed_btn",
            width="stretch",
            on_click=_seed_from_faculty,
        )

    if not quizzes:
        st.markdown(
            render_alert(
                "info",
                "Empty Assessment Catalog",
                "No quizzes exist in `quiz_app.db` yet. Click **Quick Create Quiz** or **Seed Sample Data** above.",
            ),
            unsafe_allow_html=True,
        )
        return

    st.divider()
    c_left, c_right = st.columns(2, gap="large")
    with c_left:
        st.markdown("### Recently Created Quizzes")
        for q in quizzes[:5]:
            st.markdown(
                f"- **`{q['quiz_code']}` · {q['subject']}** — {q['topic']} "
                f"(`{q['difficulty']}` · {q['question_count']} Qs · {q['attempt_count']} attempt(s))"
            )

    with c_right:
        st.markdown("### Recent Student Attempts")
        if not attempts:
            st.caption("No student attempts recorded yet (demo data or live submissions appear here).")
        else:
            st.caption("Seeded sample students represent fictional demo records.")
            for att in attempts[:5]:
                st.markdown(
                    f"- **#{att['attempt_id']} · {att['student_name']}** — {att['subject']} "
                    f"(`{att['score']}/{att['total_questions']}` · **{att['percentage']:.1f}%** · {att['tier']})"
                )

    if subj_perf:
        st.markdown("### Subject-Wise Performance")
        st.dataframe(
            subj_perf,
            width="stretch",
            hide_index=True,
            column_config={
                "subject": st.column_config.TextColumn("Subject"),
                "attempt_count": st.column_config.NumberColumn("Attempts", width="small"),
                "avg_percentage": st.column_config.ProgressColumn("Average %", min_value=0.0, max_value=100.0, format="%.1f%%"),
                "best_percentage": st.column_config.NumberColumn("Best %", format="%.1f%%"),
                "lowest_percentage": st.column_config.NumberColumn("Lowest %", format="%.1f%%"),
            },
        )


def render_question_bank() -> None:
    """3C. Question Bank Catalog + Self-Healing Bank Health queue."""
    st.markdown(
        render_page_header(
            title="Question Bank",
            subtitle="Search verified bank questions, inspect empirical item health, and review non-destructive repair proposals.",
            eyebrow="FACULTY PORTAL · QUESTION BANK",
            pills_html=render_status_pill("READ-ONLY CATALOG + SELF-HEALING QUEUE", kind="info"),
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("qbank_subtab") is None:
        st.session_state["qbank_subtab"] = st.session_state.get("_prev_qbank_subtab", "Question Catalog")

    subtab = st.segmented_control(
        "Bank View",
        options=["Question Catalog", "Bank Health & Self-Healing"],
        key="qbank_subtab",
        on_change=lambda: (
            st.session_state.update(
                {
                    "_prev_qbank_subtab": st.session_state.get("qbank_subtab")
                    or st.session_state.get("_prev_qbank_subtab", "Question Catalog")
                }
            )
        ),
    ) or st.session_state.get("_prev_qbank_subtab", "Question Catalog")

    if subtab == "Bank Health & Self-Healing":
        from views.bank_health import render_bank_health_panel

        render_bank_health_panel()
        return

    try:
        all_items = db.get_question_bank()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Bank Load Failed", f"Database error: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not all_items:
        st.markdown(
            render_alert(
                "info",
                "Question Bank Is Empty",
                "Create a quiz or load sample quizzes from Faculty Overview to populate the Question Bank.",
            ),
            unsafe_allow_html=True,
        )
        return

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.4, 1.0, 1.0, 0.8], gap="medium")
        with f1:
            search_q = st.text_input("Search Question Text", key="qbank_search", placeholder="Keyword in stem or explanation...")
        with f2:
            subj_opts = ["All subjects"] + sorted({str(item["subject"]) for item in all_items})
            subj_sel = st.selectbox("Subject", options=subj_opts, key="qbank_subject")
        with f3:
            topic_q = st.text_input("Filter Topic", key="qbank_topic", placeholder="e.g., Joins, Deadlocks")
        with f4:
            diff_sel = st.selectbox("Difficulty", options=["All", "Easy", "Medium"], key="qbank_diff")

        show_answers = st.toggle("Show Answer Keys & Explanations", value=True, key="qbank_show_ans")

    filtered = db.get_question_bank(
        search=search_q,
        subject=subj_sel,
        topic=topic_q,
        difficulty=diff_sel,
    )

    st.caption(f"Showing {len(filtered)} stored question(s). Copying never modifies published questions.")
    if not filtered:
        st.markdown(
            render_alert("info", "No Questions Found", "Broaden your search keywords or reset filters."),
            unsafe_allow_html=True,
        )
        return

    for idx, item in enumerate(filtered[:30], start=1):
        qid_pk = int(item["question_id"])
        prov = str(item.get("provenance") or "faculty")
        rev_stat = str(item.get("review_status") or "approved")
        ev_stat = str(item.get("evidence_status") or "evidence_missing")
        ev_cnt = int(item.get("evidence_count") or 0)
        q_score = item.get("quality_score")
        aud_mode = str(item.get("audit_mode") or "")
        dup_flag = str(item.get("duplicate_flag") or "")
        bloom_lvl = str(item.get("bloom_level") or "Understand")
        attempt_cnt = int(item.get("attempt_count") or 0)
        wf_stat = str(item.get("workflow_status") or "published")
        supersedes = item.get("supersedes_question_id")

        with st.container(border=True):
            score_pill = (
                render_status_pill(
                    f"Quality: {float(q_score):.1f}/100 ({aud_mode or 'AUDITED'})",
                    kind="valid" if float(q_score) >= 75.0 else "warn",
                )
                if q_score is not None
                else render_status_pill("Quality: Unaudited", kind="slate")
            )
            st.markdown(
                f'<div class="oa-pill-row" style="margin-bottom:6px;">'
                f"{render_provenance_badge(prov, rev_stat)} "
                f"{render_receipt_badge(ev_stat, rev_stat)} "
                f"{score_pill} "
                f"{render_status_pill(f'Bloom: {bloom_lvl}', kind='live')} "
                + (
                    render_status_pill(f"{ev_cnt} Receipt(s)", kind="valid")
                    if ev_cnt > 0
                    else ""
                )
                + (
                    render_status_pill(f"Supersedes Q#{supersedes}", kind="info")
                    if supersedes
                    else ""
                )
                + (
                    render_status_pill("Near-Duplicate Flagged", kind="error")
                    if dup_flag
                    else ""
                )
                + "</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                render_question_card(
                    idx,
                    len(filtered[:30]),
                    item,
                    str(item["difficulty"]),
                    show_answer=show_answers,
                    show_options=True,
                ),
                unsafe_allow_html=True,
            )
            b1, b2, b3 = st.columns([1.4, 0.9, 0.9], vertical_alignment="center")
            with b1:
                src_ref = f" · Ref: `{item['source_reference']}`" if item.get("source_reference") else ""
                att_note = f" · {attempt_cnt} attempt(s) preserved" if attempt_cnt > 0 else ""
                st.caption(f"Source: `{item['quiz_code']}` ({wf_stat}) · {item['subject']} — {item['topic']}{src_ref}{att_note}")
            with b2:
                edit_open_key = f"qbank_edit_open_{qid_pk}"
                if st.button(
                    "Close Editor" if st.session_state.get(edit_open_key) else "Safe Edit (Versioned)",
                    key=f"qbank_safe_edit_btn_{qid_pk}",
                    width="stretch",
                ):
                    st.session_state[edit_open_key] = not bool(st.session_state.get(edit_open_key, False))
                    st.rerun()
            with b3:
                st.button(
                    "Copy to New Quiz Draft",
                    key=f"qbank_copy_{qid_pk}",
                    width="stretch",
                    on_click=lambda src=item: (
                        add_question_to_draft(src, switch_to_manual=True),
                        _nav_faculty("Create Quiz"),
                    ),
                )

            if st.session_state.get(f"qbank_edit_open_{qid_pk}", False):
                is_imm = wf_stat != "draft" or attempt_cnt > 0
                with st.form(key=f"qbank_edit_form_{qid_pk}"):
                    st.caption(
                        "Published/attempted items are NEVER overwritten in place — saving creates a NEW versioned question record (`supersedes_question_id`)."
                        if is_imm
                        else "Draft unattempted question: updates draft cleanly and resets review unless re-approved."
                    )
                    nq_text = st.text_area("Question Text", value=str(item["question_text"]), height=70)
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        na = st.text_input("Option A", value=str(item["option_a"]))
                        nc = st.text_input("Option C", value=str(item["option_c"]))
                    with ec2:
                        nb = st.text_input("Option B", value=str(item["option_b"]))
                        nd = st.text_input("Option D", value=str(item["option_d"]))
                    nk1, nk2 = st.columns([0.6, 1.8])
                    with nk1:
                        nkey = st.selectbox(
                            "Correct Option",
                            options=["A", "B", "C", "D"],
                            index=["A", "B", "C", "D"].index(str(item["correct_option"]).upper()),
                        )
                    with nk2:
                        nexp = st.text_input("Explanation", value=str(item["explanation"]))
                    if st.form_submit_button("Save Versioned Revision", type="primary"):
                        try:
                            res_ver = db.edit_question_versioned(
                                qid_pk,
                                question_text=nq_text,
                                option_a=na,
                                option_b=nb,
                                option_c=nc,
                                option_d=nd,
                                correct_option=nkey,
                                explanation=nexp,
                                approve_after=(str(item.get("source_type") or "") != "ai_grounded"),
                                actor="faculty",
                            )
                            st.session_state[f"qbank_edit_open_{qid_pk}"] = False
                            st.toast(
                                f"Saved versioned revision (`{res_ver['action']}` -> Q#{res_ver['question_id']})."
                            )
                            st.rerun()
                        except (ValidationError, ValueError, sqlite3.Error) as exc:
                            st.error(str(exc))


def render_my_quizzes() -> None:
    """3D. Manage saved quizzes: search, filter, preview, duplicate, export, delete."""
    st.markdown(
        render_page_header(
            title="My Quizzes",
            subtitle="Inspect, preview, duplicate, export, or safely delete saved assessments.",
            eyebrow="FACULTY PORTAL · MY QUIZZES",
        ),
        unsafe_allow_html=True,
    )

    try:
        quizzes = db.get_all_quizzes(statuses=("published",))
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Load Failed", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not quizzes:
        st.markdown(
            render_alert("info", "No Saved Quizzes", "Create your first quiz in **Create Quiz**."),
            unsafe_allow_html=True,
        )
        return

    with st.container(border=True):
        c1, c2, c3 = st.columns([1.4, 1.0, 0.8], gap="medium")
        with c1:
            q_search = st.text_input("Search Subject, Topic or Code", key="myq_search")
        with c2:
            subj_opts = ["All subjects"] + sorted({str(q["subject"]) for q in quizzes})
            subj_f = st.selectbox("Subject", options=subj_opts, key="myq_subject")
        with c3:
            diff_f = st.selectbox("Difficulty", options=["All", "Easy", "Medium"], key="myq_diff")

    q_norm = q_search.strip().lower()
    filtered = [
        q
        for q in quizzes
        if (subj_f == "All subjects" or q["subject"] == subj_f)
        and (diff_f == "All" or q["difficulty"] == diff_f)
        and (
            not q_norm
            or q_norm in str(q["subject"]).lower()
            or q_norm in str(q["topic"]).lower()
            or q_norm in str(q["quiz_code"]).lower()
        )
    ]

    if not filtered:
        st.markdown(render_alert("info", "No Quizzes Match Filter", "Adjust filters above."), unsafe_allow_html=True)
        return

    for q in filtered:
        qid = int(q["quiz_id"])
        wf_stat = str(q.get("workflow_status") or "published")
        diff_pill = render_status_pill(q["difficulty"], kind="valid" if q["difficulty"] == "Easy" else "warn")
        wf_pill = render_status_pill(
            wf_stat.upper(),
            kind="valid" if wf_stat == "published" else ("warn" if wf_stat == "draft" else "info"),
        )
        with st.container(border=True):
            st.markdown(
                f'<div class="oa-pill-row" style="margin-bottom:6px;">'
                f'<span class="oa-code-chip">{html.escape(q["quiz_code"])}</span> '
                f"{wf_pill} "
                f"{diff_pill} "
                f"{render_status_pill(f'{q['question_count']} Qs', kind='info')} "
                f"{render_status_pill(f'{q['attempt_count']} Attempts · Avg {q['avg_percentage']:.1f}%', kind='live')}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(f"**{q['subject']}** — {q['topic']} · Created `{q['created_at_local']}`")

            if wf_stat == "draft" and int(q["question_count"]) >= 5:
                if st.button(f"Publish Draft #{qid} to Student Portal", key=f"myq_pub_{qid}", type="primary"):
                    new_code = db.publish_draft_quiz(qid)
                    st.toast(f"Published {new_code} to Student Portal!", icon="✅")
                    st.rerun()

            full_q = db.get_quiz_with_questions(qid)
            export_str = json.dumps(
                {
                    "quiz_id": qid,
                    "quiz_code": q["quiz_code"],
                    "subject": q["subject"],
                    "topic": q["topic"],
                    "difficulty": q["difficulty"],
                    "questions": [
                        {
                            "question_text": item["question_text"],
                            "option_a": item["option_a"],
                            "option_b": item["option_b"],
                            "option_c": item["option_c"],
                            "option_d": item["option_d"],
                            "correct_option": item["correct_option"],
                            "explanation": item["explanation"],
                        }
                        for item in (full_q["questions"] if full_q else [])
                    ],
                },
                indent=2,
            )

            row1_a, row1_b, row1_c = st.columns(3, gap="small")
            with row1_a:
                if st.button("Open Preview", key=f"myq_open_{qid}", width="stretch"):
                    cur_open = st.session_state.get("myq_open_id")
                    st.session_state["myq_open_id"] = None if cur_open == qid else qid
            with row1_b:
                st.button(
                    "Student View",
                    key=f"myq_stu_{qid}",
                    width="stretch",
                    on_click=_open_student_preview,
                    args=(qid,),
                )
            with row1_c:
                if st.button("Duplicate", key=f"myq_dup_{qid}", width="stretch"):
                    new_id = db.duplicate_quiz(qid)
                    st.toast(f"Duplicated to {db.format_quiz_code(new_id)}!", icon="📄")
                    st.rerun()

            row2_a, row2_b = st.columns(2, gap="small")
            with row2_a:
                st.download_button(
                    "Export JSON",
                    data=export_str,
                    file_name=f"quiz_{qid}.json",
                    mime="application/json",
                    key=f"myq_exp_{qid}",
                    width="stretch",
                )
            with row2_b:
                if st.button("Delete", key=f"myq_del_{qid}", width="stretch"):
                    st.session_state["myq_confirm_delete_id"] = qid

            if st.session_state.get("myq_confirm_delete_id") == qid:
                st.markdown(
                    render_alert(
                        "warn",
                        f"Confirm Deletion of {q['quiz_code']}",
                        "Deleting this quiz permanently removes its questions and linked student attempts via SQLite CASCADE.",
                    ),
                    unsafe_allow_html=True,
                )
                d1, d2 = st.columns(2, gap="medium")
                with d1:
                    if st.button("Confirm Delete", key=f"myq_del_yes_{qid}", type="primary", width="stretch"):
                        db.delete_quiz(qid)
                        st.session_state["myq_confirm_delete_id"] = None
                        if st.session_state.get("myq_open_id") == qid:
                            st.session_state["myq_open_id"] = None
                        st.rerun()
                with d2:
                    if st.button("Cancel", key=f"myq_del_no_{qid}", width="stretch"):
                        st.session_state["myq_confirm_delete_id"] = None
                        st.rerun()

            if st.session_state.get("myq_open_id") == qid and full_q:
                show_k = st.toggle("Show Answer Key", value=True, key=f"myq_key_{qid}")
                for idx, qs in enumerate(full_q["questions"], start=1):
                    st.markdown(
                        render_question_card(idx, len(full_q["questions"]), qs, str(q["difficulty"]), show_answer=show_k),
                        unsafe_allow_html=True,
                    )

            import scoring as _cat_scoring

            with st.expander("Hint Ladder Policy & Credit Schedule", expanded=False):
                cur_en = bool(q.get("hints_enabled", True))
                cur_pr = str(q.get("credit_preset") or "standard")
                preset_keys = list(_cat_scoring.HINT_CREDIT_PRESETS.keys())
                if cur_pr not in preset_keys:
                    cur_pr = "standard"
                hc1, hc2, hc3 = st.columns([0.9, 1.4, 0.8], gap="small", vertical_alignment="bottom")
                with hc1:
                    new_en = st.toggle("Enable Hints", value=cur_en, key=f"myq_hint_en_{qid}")
                with hc2:
                    new_pr = st.selectbox(
                        "Partial Credit Preset",
                        options=preset_keys,
                        index=preset_keys.index(cur_pr),
                        format_func=lambda k: _cat_scoring.HINT_CREDIT_PRESETS[k]["label"],
                        key=f"myq_hint_pr_{qid}",
                        disabled=not bool(new_en),
                    )
                with hc3:
                    if st.button("Save Policy", key=f"myq_hint_save_{qid}", width="stretch"):
                        db.save_quiz_settings(qid, hints_enabled=bool(new_en), credit_preset=str(new_pr))
                        st.toast(f"Saved Hint Ladder policy for {q['quiz_code']}.")
                        st.rerun()


def render_assignments() -> None:
    """3E. Assignments & Sessions view exposing published quiz join codes & participation."""
    st.markdown(
        render_page_header(
            title="Assignments & Sessions",
            subtitle="Share deterministic assessment join codes with students and inspect participation across published quizzes.",
            eyebrow="FACULTY PORTAL · DELIVERY & SESSIONS",
            pills_html=render_status_pill("LOCAL DEMO CATALOG", kind="info"),
        ),
        unsafe_allow_html=True,
    )

    try:
        quizzes = db.get_all_quizzes(statuses=("published",))
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Catalog Error", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not quizzes:
        st.markdown(
            render_alert("info", "No Published Sessions", "Publish an assessment in **Create Quiz** to generate a join code."),
            unsafe_allow_html=True,
        )
        return

    st.caption(
        "Demo Scope: Every published SQLite quiz acts as an active session discoverable in the Student Portal via its deterministic code (`QF-xxxxx`)."
    )

    for q in quizzes:
        qid = int(q["quiz_id"])
        code = str(q["quiz_code"])
        with st.container(border=True):
            c_info, c_code, c_act = st.columns([1.8, 0.9, 1.0], gap="medium", vertical_alignment="center")
            with c_info:
                st.markdown(
                    f"**{q['subject']}** — {q['topic']}  \n"
                    f"Difficulty: `{q['difficulty']}` · `{q['question_count']}` Qs · "
                    f"Participation: **{q['attempt_count']}** attempt(s) · Avg: **{q['avg_percentage']:.1f}%**"
                )
            with c_code:
                st.caption("Join Code")
                st.code(code, language="text")
            with c_act:
                st.button(
                    "Open Student Preview",
                    key=f"assign_preview_{qid}",
                    type="primary",
                    width="stretch",
                    on_click=_open_student_preview,
                    args=(qid,),
                )
