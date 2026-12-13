"""Faculty Workspace 3F — Results & Analytics (Ledger, Aggregates, Incorrect Analysis & Exports)."""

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


def _go_to_create() -> None:
    st.session_state["active_workspace"] = "Create Quiz"
    st.session_state["workspace"] = "Create Quiz"


def _go_to_student_preview() -> None:
    st.session_state["active_role"] = "student"
    st.session_state["active_workspace"] = "Discover Quizzes"
    st.session_state["workspace"] = "Discover Quizzes"
    st.session_state["faculty_preview_mode"] = True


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
    """Render Faculty Workspace 3F (Results & Analytics)."""
    st.markdown(
        render_page_header(
            title="Results & Analytics",
            subtitle="Analyze cohort scores, subject/quiz performance, missed-question hotspots, and individual student attempts.",
            eyebrow="FACULTY PORTAL · RESULTS & ANALYTICS",
            pills_html=render_status_pill("SQLITE ANALYTICS", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    try:
        attempts = db.get_all_attempts()
        quizzes = db.get_all_quizzes()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Analytics Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not attempts:
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Total Attempts", "0", accent="indigo"),
                    render_kpi_card("Average Score", "0.0%", accent="mint"),
                    render_kpi_card("Highest Score", "0.0%", accent="live"),
                    render_kpi_card("Lowest Score", "0.0%", accent="amber"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "No Attempts Recorded Yet",
                    "Wait for student submissions in the Student Portal, create a quiz first, or load fictional sample student records.",
                ),
                unsafe_allow_html=True,
            )
            a1, a2, a3 = st.columns(3, gap="medium")
            with a1:
                st.button(
                    "Open Student Portal",
                    type="primary",
                    key="history_take_quiz_btn",
                    width="stretch",
                    on_click=_go_to_student_preview,
                )
            with a2:
                st.button(
                    "Go to Create Quiz",
                    key="history_go_generate_btn",
                    width="stretch",
                    on_click=_go_to_create,
                )
            with a3:
                st.button(
                    "Load sample data",
                    key="history_seed_btn",
                    width="stretch",
                    on_click=_seed_from_history,
                )
        return

    # 4 Filters: Student, Subject, Quiz, Difficulty
    subjects = ["All subjects"] + sorted({str(a["subject"]) for a in attempts})
    students = ["All students"] + sorted({str(a["student_name"]) for a in attempts})
    quiz_map = {
        int(q["quiz_id"]): f"{q['quiz_code']} · {q['subject']} — {q['topic']}"
        for q in quizzes
    }
    quiz_filter_opts: list[int | None] = [None] + list(quiz_map.keys())

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.0, 1.0, 1.3, 0.8], gap="medium")
        with f1:
            stud_filter = st.selectbox("Student", options=students, key="history_student_filter")
        with f2:
            subj_filter = st.selectbox("Subject", options=subjects, key="history_subject_filter")
        with f3:
            quiz_filter = st.selectbox(
                "Quiz",
                options=quiz_filter_opts,
                key="history_quiz_filter",
                format_func=lambda qid: "All quizzes" if qid is None else quiz_map[int(qid)],
            )
        with f4:
            diff_filter = st.selectbox(
                "Difficulty",
                options=["All", "Easy", "Medium"],
                key="history_diff_filter",
            )
        st.caption("Fictional demo student names (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`).")

    filtered = [
        a
        for a in attempts
        if (subj_filter == "All subjects" or a["subject"] == subj_filter)
        and (stud_filter == "All students" or a["student_name"] == stud_filter)
        and (quiz_filter is None or int(a["quiz_id"]) == int(quiz_filter))
        and (diff_filter == "All" or a["difficulty"] == diff_filter)
    ]

    if not filtered:
        st.markdown(
            render_alert(
                "info",
                "No Matching Attempts",
                "Adjust Student, Subject, Quiz, or Difficulty filters above.",
            ),
            unsafe_allow_html=True,
        )
        return

    # Live KPI aggregates calculated cleanly from filtered SQLite attempt rows.
    pcts = [float(a["percentage"]) for a in filtered]
    avg_pct = round(sum(pcts) / len(pcts), 1)
    high_pct = round(max(pcts), 1)
    low_pct = round(min(pcts), 1)

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Total Attempts", str(len(filtered)), accent="indigo"),
                render_kpi_card("Average Score", f"{avg_pct:.1f}%", accent="mint"),
                render_kpi_card("Highest Score", f"{high_pct:.1f}%", accent="live"),
                render_kpi_card("Lowest Score", f"{low_pct:.1f}%", accent="amber"),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    tab_ledger, tab_agg, tab_misses = st.tabs(
        ["Attempt Ledger & Review", "Subject & Quiz Breakdown", "Incorrect-Question Analysis"]
    )

    with tab_ledger:
        ex1, ex2 = st.columns([1.6, 0.9], vertical_alignment="center")
        with ex1:
            st.caption("Click a table row or pick an attempt below to inspect question-level answers.")
        with ex2:
            st.download_button(
                "Export CSV Analytics",
                data=scoring.build_analytics_csv(filtered),
                file_name="quizforge_analytics.csv",
                mime="text/csv",
                key="history_export_csv_btn",
                width="stretch",
            )

        table_rows = [
            {
                "attempt_id": int(a["attempt_id"]),
                "student_name": a["student_name"],
                "subject": a["subject"],
                "score_display": f"{a['score']}/{a['total_questions']}",
                "percentage": float(a["percentage"]),
                "tier": a["tier"],
                "quiz_code": a["quiz_code"],
                "topic": a["topic"],
                "difficulty": a["difficulty"],
                "unanswered": int(a["unanswered"]),
                "attempted_at": a["attempted_at_local"] or a["attempted_at"],
            }
            for a in filtered
        ]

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
                "score_display": st.column_config.TextColumn("Score", width="small"),
                "percentage": st.column_config.ProgressColumn(
                    "Accuracy", min_value=0.0, max_value=100.0, format="%.1f%%"
                ),
                "tier": st.column_config.TextColumn("Tier"),
                "quiz_code": st.column_config.TextColumn("Code", width="small"),
                "topic": st.column_config.TextColumn("Topic"),
                "difficulty": st.column_config.TextColumn("Diff", width="small"),
                "unanswered": st.column_config.NumberColumn("Blank", width="small"),
                "attempted_at": st.column_config.TextColumn("Attempted"),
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
                    f"#{aid} · {row_lookup[aid]['student_name']} · {row_lookup[aid]['quiz_code']} · "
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
        else:
            st.markdown(f"### Attempt #{selected_attempt_id} · Detailed Question Review")
            st.markdown(
                render_status_pill(str(details["quiz_code"]), "info")
                + " "
                + render_status_pill(f"{details['subject']} · {details['topic']}", "info")
                + " "
                + render_status_pill(str(details["difficulty"]), "warn" if details["difficulty"] == "Medium" else "valid"),
                unsafe_allow_html=True,
            )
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

            c_filt, c_dl = st.columns([1.2, 1.0], gap="medium", vertical_alignment="bottom")
            with c_filt:
                review_filter = st.segmented_control(
                    "Filter Questions",
                    options=["All questions", "Incorrect only"],
                    key="history_review_filter",
                    on_change=_keep_history_filter,
                )
            with c_dl:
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
            else:
                for item in items:
                    st.markdown(
                        render_review_card(
                            item["question_number"],
                            item,
                            item["selected_option"],
                            item["correct_option"],
                            show_personal_signals=False,
                        ),
                        unsafe_allow_html=True,
                    )

    with tab_agg:
        st.markdown("### Subject-Wise Results")
        st.dataframe(
            db.get_subject_performance(),
            width="stretch",
            hide_index=True,
            column_config={
                "subject": st.column_config.TextColumn("Subject"),
                "attempt_count": st.column_config.NumberColumn("Attempts", width="small"),
                "avg_percentage": st.column_config.ProgressColumn("Average %", min_value=0.0, max_value=100.0, format="%.1f%%"),
                "best_percentage": st.column_config.NumberColumn("Highest %", format="%.1f%%"),
                "lowest_percentage": st.column_config.NumberColumn("Lowest %", format="%.1f%%"),
            },
        )

        st.markdown("### Quiz-Wise Results")
        st.dataframe(
            db.get_quiz_performance_summary(),
            width="stretch",
            hide_index=True,
            column_config={
                "quiz_code": st.column_config.TextColumn("Code", width="small"),
                "subject": st.column_config.TextColumn("Subject"),
                "topic": st.column_config.TextColumn("Topic"),
                "difficulty": st.column_config.TextColumn("Diff", width="small"),
                "attempt_count": st.column_config.NumberColumn("Attempts", width="small"),
                "avg_percentage": st.column_config.ProgressColumn("Average %", min_value=0.0, max_value=100.0, format="%.1f%%"),
                "highest_percentage": st.column_config.NumberColumn("Best %", format="%.1f%%"),
                "lowest_percentage": st.column_config.NumberColumn("Low %", format="%.1f%%"),
            },
        )

        st.markdown("### Cohort Hint Ladder Usage (Aggregate Only)")
        st.caption(
            "Aggregate diagnostic summary across completed submissions — personal confidence/timing signals stay scoped strictly to each student."
        )
        hint_stats = db.get_faculty_hint_analytics(
            subject=subj_filter,
            quiz_id=quiz_filter,
            difficulty=diff_filter,
        )
        if hint_stats["total_responses"] == 0:
            st.caption("No Hint Ladder / diagnostic responses recorded yet under current filters.")
        else:
            rungs_map = hint_stats["rungs"]
            st.markdown(
                render_kpi_grid(
                    [
                        render_kpi_card("Diagnostic Responses", str(hint_stats["total_responses"]), accent="indigo"),
                        render_kpi_card(
                            "Hint Usage Rate",
                            f"{hint_stats['hint_rate_pct']:.1f}%",
                            hint=f"R1:{rungs_map.get(1,0)} · R2:{rungs_map.get(2,0)} · R3:{rungs_map.get(3,0)}",
                            accent="amber",
                        ),
                        render_kpi_card(
                            "Unassisted Accuracy",
                            f"{hint_stats['unassisted_accuracy_pct']:.1f}%",
                            accent="mint",
                        ),
                        render_kpi_card(
                            "Hint-Assisted Accuracy",
                            f"{hint_stats['assisted_accuracy_pct']:.1f}%",
                            hint=f"Avg Credit {hint_stats['avg_awarded_credit_pct']:.1f}%",
                            accent="live",
                        ),
                    ],
                    cols=4,
                ),
                unsafe_allow_html=True,
            )
            if hint_stats["by_quiz"]:
                st.dataframe(hint_stats["by_quiz"], width="stretch", hide_index=True)

    with tab_misses:
        st.markdown("### Most Missed Questions Across Cohort")
        hotspots = db.get_incorrect_question_hotspots(
            subject=subj_filter,
            quiz_id=quiz_filter,
            student_name=stud_filter,
            difficulty=diff_filter,
        )
        if not hotspots:
            st.markdown(
                render_alert(
                    "valid",
                    "Zero Missed Questions in Current Filter",
                    "All recorded answers matching the selected filters were correct.",
                ),
                unsafe_allow_html=True,
            )
        else:
            st.dataframe(
                hotspots,
                width="stretch",
                hide_index=True,
                column_config={
                    "quiz_code": st.column_config.TextColumn("Code", width="small"),
                    "subject": st.column_config.TextColumn("Subject"),
                    "topic": st.column_config.TextColumn("Topic"),
                    "difficulty": st.column_config.TextColumn("Diff", width="small"),
                    "question_text": st.column_config.TextColumn("Question Stem"),
                    "correct_option": st.column_config.TextColumn("Key", width="small"),
                    "miss_count": st.column_config.NumberColumn("Misses", width="small"),
                    "unanswered_count": st.column_config.NumberColumn("Blank", width="small"),
                },
            )
            st.button(
                "Open Misconception Radar & Reteach →",
                key="history_open_radar_btn",
                on_click=lambda: (
                    st.session_state.update({"active_workspace": "Misconception Radar", "workspace": "Misconception Radar"})
                ),
            )
