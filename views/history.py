"""Workspace 3 — History & Review (Cohort Metrics, Attempt Ledger & Question Review)."""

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
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_results_summary,
    render_review_card,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def _go_to_arena() -> None:
    st.session_state["workspace"] = "Student Arena"
    st.session_state["_prev_workspace"] = "Student Arena"


def _go_to_studio() -> None:
    st.session_state["workspace"] = "Generate"
    st.session_state["_prev_workspace"] = "Generate"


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
            "_prev_history_review_filter", "All questions"
        )
    else:
        st.session_state["_prev_history_review_filter"] = st.session_state["history_review_filter"]


def render() -> None:
    """Render Workspace 3 (History & Review)."""
    st.markdown(
        render_page_header(
            title="History & Review",
            subtitle="Explore saved attempts, compare performance and inspect question-level feedback.",
            eyebrow="HISTORY & REVIEW",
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

    best_hint = (
        f"Avg {stats['best_subject_avg']:.1f}%"
        if stats["total_attempts"] > 0
        else "No attempts yet"
    )
    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Total Attempts", str(stats["total_attempts"]), accent="indigo"),
                render_kpi_card(
                    "Average Score %",
                    f"{stats['avg_percentage']:.1f}%",
                    hint=f"Peak: {stats['best_percentage']:.1f}%",
                    accent="mint",
                ),
                render_kpi_card("Best Subject", str(stats["best_subject"]), hint=best_hint, accent="amber"),
                render_kpi_card(
                    "Quizzes Created",
                    str(stats["quizzes_created"]),
                    hint=f"{stats['total_questions']} questions",
                    accent="slate",
                ),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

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
                    "Take a quiz in Student Arena before attempt history appears, generate a new quiz first, or load fictional sample student data.",
                ),
                unsafe_allow_html=True,
            )
            a1, a2, a3 = st.columns(3, gap="medium")
            with a1:
                st.button(
                    "Go to Student Arena",
                    type="primary",
                    key="history_take_quiz_btn",
                    width="stretch",
                    on_click=_go_to_arena,
                )
            with a2:
                st.button(
                    "Go to Generate",
                    key="history_go_generate_btn",
                    width="stretch",
                    on_click=_go_to_studio,
                )
            with a3:
                st.button(
                    "Load sample data",
                    key="history_seed_btn",
                    width="stretch",
                    on_click=_seed_from_history,
                )
        return

    subjects = ["All subjects"] + sorted({str(a["subject"]) for a in attempts})
    students = ["All students"] + sorted({str(a["student_name"]) for a in attempts})

    with st.container(border=True):
        f1, f2 = st.columns(2, gap="medium")
        with f1:
            subj_filter = st.selectbox("Filter by Subject", options=subjects, key="history_subject_filter")
        with f2:
            stud_filter = st.selectbox("Filter by Student", options=students, key="history_student_filter")

        st.caption("Seeded sample students (e.g., Aarav Sharma, Meera Nair) represent fictional demo learners.")

        filtered = [
            a
            for a in attempts
            if (subj_filter == "All subjects" or a["subject"] == subj_filter)
            and (stud_filter == "All students" or a["student_name"] == stud_filter)
        ]

        if not filtered:
            st.markdown(
                render_alert(
                    "info",
                    "No Matching Attempts",
                    "Adjust the subject or student filter above (or reset to 'All subjects' / 'All students').",
                ),
                unsafe_allow_html=True,
            )
            return

        table_rows = [
            {
                "attempt_id": int(a["attempt_id"]),
                "attempted_at": a["attempted_at_local"] or a["attempted_at"],
                "student_name": a["student_name"],
                "subject": a["subject"],
                "topic": a["topic"],
                "difficulty": a["difficulty"],
                "score_display": f"{a['score']}/{a['total_questions']}",
                "percentage": float(a["percentage"]),
                "unanswered": int(a["unanswered"]),
                "tier": a["tier"],
            }
            for a in filtered
        ]

        st.markdown("### Attempts Ledger")
        st.caption("Click a table row or choose an attempt below to inspect every question.")

        selection_state = st.dataframe(
            table_rows,
            key="history_attempts_df",
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            column_config={
                "attempt_id": st.column_config.NumberColumn("ID", format="#%d", width="small"),
                "attempted_at": st.column_config.TextColumn("Date / Time"),
                "student_name": st.column_config.TextColumn("Student"),
                "subject": st.column_config.TextColumn("Subject"),
                "topic": st.column_config.TextColumn("Topic"),
                "difficulty": st.column_config.TextColumn("Difficulty", width="small"),
                "score_display": st.column_config.TextColumn("Score", width="small"),
                "percentage": st.column_config.ProgressColumn(
                    "Percentage", min_value=0.0, max_value=100.0, format="%.1f%%"
                ),
                "unanswered": st.column_config.NumberColumn("Unanswered", width="small"),
                "tier": st.column_config.TextColumn("Mastery Tier"),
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

    try:
        details = db.get_attempt_details(selected_attempt_id)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Attempt Read Failed", f"Could not load Attempt #{selected_attempt_id}: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if details is None:
        st.markdown(
            render_alert("error", "Attempt Missing", f"Could not load Attempt #{selected_attempt_id}."),
            unsafe_allow_html=True,
        )
        return

    st.markdown(f"### Attempt #{selected_attempt_id} · Detailed Question Review")

    st.markdown(
        render_results_summary(
            details["percentage"],
            details["tier"],
            [
                render_kpi_card("Student", str(details["student_name"]), hint=str(details["attempted_at_local"]), accent="indigo"),
                render_kpi_card("Correct", str(details["correct"]), hint=f"of {details['total_questions']}", accent="mint"),
                render_kpi_card("Incorrect", str(details["incorrect"]), accent="rose"),
                render_kpi_card("Unanswered", str(details["unanswered"]), accent="amber"),
            ],
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("history_review_filter") is None:
        st.session_state["history_review_filter"] = st.session_state.get(
            "_prev_history_review_filter", "All questions"
        )

    c_filt, c_dl = st.columns([1.2, 1.0], gap="medium")
    with c_filt:
        review_filter = st.segmented_control(
            "Filter Questions",
            options=["All questions", "Incorrect only"],
            key="history_review_filter",
            on_change=_keep_history_filter,
        )
    with c_dl:
        st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
        st.download_button(
            "Download review report (.md)",
            data=scoring.build_review_markdown(details),
            file_name=f"attempt_{selected_attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            type="primary",
            key="history_download_md_btn",
            width="stretch",
        )

    active_filter = review_filter or st.session_state.get(
        "_prev_history_review_filter", "All questions"
    )
    items: list[dict[str, Any]] = list(details["per_question"])
    if active_filter == "Incorrect only":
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
