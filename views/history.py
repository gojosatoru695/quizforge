"""Workspace 3 — Attempt History, Cohort KPIs, Review & Markdown Export."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

import streamlit as st

import db
import scoring
from seed_db import seed_database
from styles import (
    render_alert,
    render_hero,
    render_kpi_card,
    render_progress_bar,
    render_review_card,
    render_score_ring,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def _go_to_arena() -> None:
    st.session_state["workspace"] = "Student Arena"
    st.session_state["_prev_workspace"] = "Student Arena"


def _seed_from_history() -> None:
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Database seeded: {counts['quizzes']} quizzes, "
            f"{counts['questions']} questions, {counts['attempts']} attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = f"Database seed failed: {exc}"


def _keep_history_filter() -> None:
    if st.session_state.get("history_review_filter") is None:
        st.session_state["history_review_filter"] = st.session_state.get(
            "_prev_history_review_filter", "All Questions"
        )
    else:
        st.session_state["_prev_history_review_filter"] = st.session_state["history_review_filter"]


def render() -> None:
    """Render Workspace 3 (History & Review)."""
    st.markdown(
        render_hero(
            title="History & Review Analytics",
            subtitle="Inspect cohort metrics, filter past attempts by subject or student, review missed questions, and export Markdown reports.",
            eyebrow="WORKSPACE 03 · HISTORY & REVIEW",
            pills_html=render_status_pill("SQLITE ANALYTICS", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    try:
        stats = db.get_dashboard_stats()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Analytics Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        st.markdown(
            render_kpi_card("Total Attempts", str(stats["total_attempts"]), accent="indigo"),
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            render_kpi_card(
                "Average Score %",
                f"{stats['avg_percentage']:.1f}%",
                hint=f"Peak: {stats['best_percentage']:.1f}%",
                accent="mint",
            ),
            unsafe_allow_html=True,
        )
    with k3:
        best_hint = (
            f"Avg {stats['best_subject_avg']:.1f}%"
            if stats["total_attempts"] > 0
            else "No attempts yet"
        )
        st.markdown(
            render_kpi_card("Best Subject", str(stats["best_subject"]), hint=best_hint, accent="amber"),
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            render_kpi_card(
                "Quizzes Created",
                str(stats["quizzes_created"]),
                hint=f"{stats['total_questions']} total questions",
                accent="slate",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    try:
        attempts = db.get_all_attempts()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Attempt History Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return
    if not attempts:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "No Attempts Recorded Yet",
                    "Take a quiz in the Student Arena or seed sample student attempts to explore analytics.",
                ),
                unsafe_allow_html=True,
            )
            a1, a2 = st.columns(2, gap="medium")
            with a1:
                st.button(
                    "Seed Sample Data",
                    type="primary",
                    key="history_seed_btn",
                    width="stretch",
                    on_click=_seed_from_history,
                )
            with a2:
                st.button(
                    "Take a quiz",
                    key="history_take_quiz_btn",
                    width="stretch",
                    on_click=_go_to_arena,
                )
        return

    subjects = ["All Subjects"] + sorted({str(a["subject"]) for a in attempts})
    students = ["All Students"] + sorted({str(a["student_name"]) for a in attempts})

    with st.container(border=True):
        f1, f2 = st.columns(2, gap="medium")
        with f1:
            subj_filter = st.selectbox("Filter by Subject", options=subjects, key="history_subject_filter")
        with f2:
            stud_filter = st.selectbox("Filter by Student", options=students, key="history_student_filter")

        filtered = [
            a
            for a in attempts
            if (subj_filter == "All Subjects" or a["subject"] == subj_filter)
            and (stud_filter == "All Students" or a["student_name"] == stud_filter)
        ]

        if not filtered:
            st.markdown(
                render_alert(
                    "info",
                    "No Matching Attempts",
                    "Adjust the subject or student filter above to inspect recorded attempts.",
                ),
                unsafe_allow_html=True,
            )
            return

        table_rows = [
            {
                "attempt_id": int(a["attempt_id"]),
                "student_name": a["student_name"],
                "subject": a["subject"],
                "topic": a["topic"],
                "difficulty": a["difficulty"],
                "score_display": f"{a['score']}/{a['total_questions']}",
                "percentage": float(a["percentage"]),
                "unanswered": int(a["unanswered"]),
                "tier": a["tier"],
                "attempted_at": a["attempted_at_local"] or a["attempted_at"],
            }
            for a in filtered
        ]

        st.markdown("### Attempts Ledger")
        st.caption("Click a table row or choose an attempt ID below to inspect every question.")

        selection_state = st.dataframe(
            table_rows,
            key="history_attempts_df",
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            column_config={
                "attempt_id": st.column_config.NumberColumn("ID", format="#%d", width="small"),
                "student_name": st.column_config.TextColumn("Student"),
                "subject": st.column_config.TextColumn("Subject"),
                "topic": st.column_config.TextColumn("Topic"),
                "difficulty": st.column_config.TextColumn("Difficulty", width="small"),
                "score_display": st.column_config.TextColumn("Score", width="small"),
                "percentage": st.column_config.ProgressColumn(
                    "Percentage", min_value=0.0, max_value=100.0, format="%.1f%%"
                ),
                "unanswered": st.column_config.NumberColumn("Skipped", width="small"),
                "tier": st.column_config.TextColumn("Mastery Tier"),
                "attempted_at": st.column_config.TextColumn("Attempted (Local)"),
            },
        )

        selected_rows: list[int] = []
        if selection_state and hasattr(selection_state, "selection"):
            selected_rows = list(getattr(selection_state.selection, "rows", []) or [])

        if selected_rows and selected_rows != st.session_state.get("_last_history_df_rows"):
            row_idx = selected_rows[0]
            if 0 <= row_idx < len(table_rows):
                chosen_from_df = int(table_rows[row_idx]["attempt_id"])
                st.session_state["history_attempt_id"] = chosen_from_df
                st.session_state["history_attempt_select"] = chosen_from_df
            st.session_state["_last_history_df_rows"] = selected_rows
        elif not selected_rows:
            st.session_state["_last_history_df_rows"] = []

        filtered_ids = [row["attempt_id"] for row in table_rows]
        row_lookup = {row["attempt_id"]: row for row in table_rows}

        preferred_id = st.session_state.get("history_attempt_id")
        if st.session_state.get("history_attempt_select") not in row_lookup:
            st.session_state["history_attempt_select"] = (
                preferred_id if preferred_id in row_lookup else filtered_ids[0]
            )

        selected_attempt_id = int(
            st.selectbox(
                "Inspect Attempt",
                options=filtered_ids,
                key="history_attempt_select",
                format_func=lambda aid: (
                    f"#{aid} · {row_lookup[aid]['student_name']} · "
                    f"{row_lookup[aid]['subject']} ({row_lookup[aid]['score_display']} · "
                    f"{row_lookup[aid]['percentage']:.1f}%)"
                ),
            )
        )
        st.session_state["history_attempt_id"] = selected_attempt_id

    details = db.get_attempt_details(selected_attempt_id)
    if details is None:
        st.markdown(
            render_alert("error", "Attempt Missing", f"Could not load Attempt #{selected_attempt_id}."),
            unsafe_allow_html=True,
        )
        return

    st.markdown(f"### Attempt #{selected_attempt_id} · Detailed Question Review")

    d_ring, d1, d2, d3, d4 = st.columns([1.4, 0.9, 0.9, 0.9, 0.9], gap="small")
    with d_ring:
        st.markdown(
            render_score_ring(details["percentage"], details["tier"]),
            unsafe_allow_html=True,
        )
    with d1:
        st.markdown(
            render_kpi_card("Student", str(details["student_name"]), hint=str(details["attempted_at_local"]), accent="indigo"),
            unsafe_allow_html=True,
        )
    with d2:
        st.markdown(
            render_kpi_card("Correct", str(details["correct"]), hint=f"of {details['total_questions']}", accent="mint"),
            unsafe_allow_html=True,
        )
    with d3:
        st.markdown(
            render_kpi_card("Incorrect", str(details["incorrect"]), accent="rose"),
            unsafe_allow_html=True,
        )
    with d4:
        st.markdown(
            render_kpi_card("Unanswered", str(details["unanswered"]), accent="amber"),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
    st.markdown(
        render_progress_bar(
            int(details["correct"]),
            int(details["total_questions"]),
            label=f"Accuracy · {details['percentage']:.1f}%",
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("history_review_filter") is None:
        st.session_state["history_review_filter"] = st.session_state.get(
            "_prev_history_review_filter", "All Questions"
        )

    c_filt, c_dl = st.columns([1.2, 1.0], gap="medium")
    with c_filt:
        review_filter = st.segmented_control(
            "Filter Questions",
            options=["All Questions", "Incorrect Only"],
            key="history_review_filter",
            on_change=_keep_history_filter,
        )
    with c_dl:
        st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
        st.download_button(
            "Download Review Report (.md)",
            data=scoring.build_review_markdown(details),
            file_name=f"attempt_{selected_attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            type="primary",
            key="history_download_md_btn",
            width="stretch",
        )

    active_filter = review_filter or st.session_state.get(
        "_prev_history_review_filter", "All Questions"
    )
    items: list[dict[str, Any]] = list(details["per_question"])
    if active_filter == "Incorrect Only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_alert(
                "valid",
                "Zero Missed Questions",
                f"{details['student_name']} answered every question correctly on Attempt #{selected_attempt_id}.",
            ),
            unsafe_allow_html=True,
        )
        return

    for item in items:
        st.markdown(
            render_review_card(
                item["question_number"],
                item,
                item["selected_option"],
                item["correct_option"],
            ),
            unsafe_allow_html=True,
        )
