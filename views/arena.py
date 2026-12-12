"""Workspace 2 — Student Arena (Start Setup, Focus/Exam Modes, Scoring & Review)."""

from __future__ import annotations

import re
import sqlite3
from typing import Any
from uuid import uuid4

import streamlit as st

import db
import scoring
from seed_db import seed_database
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_progress_bar,
    render_question_card,
    render_results_summary,
    render_review_card,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def _go_to_studio() -> None:
    st.session_state["workspace"] = "Generate"
    st.session_state["_prev_workspace"] = "Generate"


def _seed_from_arena() -> None:
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Database seeded: {counts['quizzes']} quizzes, "
            f"{counts['questions']} questions, {counts['attempts']} attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = f"Database seed failed: {exc}"


def _keep_view_mode() -> None:
    if st.session_state.get("arena_view_mode") is None:
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )
    else:
        st.session_state["_prev_arena_view_mode"] = st.session_state["arena_view_mode"]


def _sync_student_name() -> None:
    if "arena_student_name" in st.session_state:
        st.session_state["_saved_student_name"] = st.session_state["arena_student_name"]


def _sync_selected_quiz() -> None:
    if "arena_quiz_selector" in st.session_state:
        st.session_state["active_quiz_id"] = int(st.session_state["arena_quiz_selector"])


def _keep_review_filter() -> None:
    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All questions"
        )
    else:
        st.session_state["_prev_arena_review_filter"] = st.session_state["arena_review_filter"]


def _record_answer(quiz_id: int, question_id: int, radio_key: str) -> None:
    choice = st.session_state.get(radio_key)
    answers_store = st.session_state.setdefault("answers", {})
    quiz_answers = answers_store.setdefault(quiz_id, {})
    if choice in ("A", "B", "C", "D"):
        quiz_answers[question_id] = choice
        st.session_state["arena_confirm_unanswered"] = False


def _set_focus_index(index: int) -> None:
    st.session_state["arena_q_index"] = index


def _back_to_setup(quiz_id: int) -> None:
    started_ids: set[int] = st.session_state.setdefault("arena_started_quiz_ids", set())
    started_ids.discard(quiz_id)
    st.session_state["arena_confirm_unanswered"] = False


def _choose_another_quiz(quiz_id: int) -> None:
    """Exit results view back to the Arena start panel without altering saved attempts."""
    st.session_state.setdefault("arena_started_quiz_ids", set()).discard(quiz_id)
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_unanswered"] = False


def _retake_quiz(quiz_id: int) -> None:
    """Clear only this quiz's in-session answers and result state; preserve DB history."""
    answers_store = st.session_state.setdefault("answers", {})
    answers_store[quiz_id] = {}
    for key in [k for k in st.session_state.keys() if str(k).startswith(f"arena_radio_{quiz_id}_")]:
        del st.session_state[key]
    st.session_state.setdefault("arena_started_quiz_ids", set()).add(quiz_id)
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex


def _open_in_history(attempt_id: int) -> None:
    st.session_state["history_attempt_id"] = attempt_id
    st.session_state["history_attempt_select"] = attempt_id
    st.session_state["workspace"] = "History & Review"
    st.session_state["_prev_workspace"] = "History & Review"


def _validate_student_name(raw_name: str) -> tuple[str | None, str | None]:
    """Validate and normalize student name (2-60 chars, nonblank, no control characters)."""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_name):
        return None, "Student Name cannot contain control characters."
    cleaned = " ".join(raw_name.strip().split())
    if len(cleaned) < 2:
        return None, "Student Name must be at least 2 characters."
    if len(cleaned) > 60:
        return None, "Student Name must be at most 60 characters."
    return cleaned, None


def _render_question_radio(
    quiz_id: int,
    question: dict[str, Any],
    order_num: int,
    total: int,
    difficulty: str,
) -> None:
    """Render question stem + interactive option radios backed by session state."""
    qid = int(question["question_id"])
    st.markdown(
        render_question_card(
            order_num,
            total,
            question,
            difficulty,
            show_answer=False,
            show_options=False,
        ),
        unsafe_allow_html=True,
    )

    options = ["A", "B", "C", "D"]
    quiz_answers = st.session_state.setdefault("answers", {}).setdefault(quiz_id, {})
    saved_choice = quiz_answers.get(qid)
    selected_idx = options.index(saved_choice) if saved_choice in options else None
    radio_key = f"arena_radio_{quiz_id}_{qid}"

    with st.container(key=f"quiz_choice_{quiz_id}_{qid}"):
        st.radio(
            label=f"Question {order_num} choices",
            options=options,
            index=selected_idx,
            format_func=lambda opt: f"{opt}.  {question[f'option_{opt.lower()}']}",
            key=radio_key,
            on_change=_record_answer,
            args=(quiz_id, qid, radio_key),
            label_visibility="collapsed",
        )


def _submit_once(quiz_id: int, student_name: str, answers_map: dict[int, str | None]) -> None:
    """Persist attempt once per submission token to guard against double submission."""
    completed_tokens: set[str] = st.session_state.setdefault("arena_completed_tokens", set())
    token = st.session_state.get("arena_submission_token") or uuid4().hex
    if token in completed_tokens or st.session_state.get("arena_submitted_attempt_id") is not None:
        return

    st.session_state["arena_submit_error"] = None
    try:
        attempt_id = db.save_attempt(quiz_id, student_name, answers_map)
    except (ValueError, sqlite3.Error) as exc:
        st.session_state["arena_submit_error"] = f"Could not save attempt: {exc}"
        return
    completed_tokens.add(token)
    st.session_state["arena_submitted_attempt_id"] = attempt_id
    st.session_state["arena_confirm_unanswered"] = False
    st.rerun()


def _render_results(attempt_id: int, quiz_id: int) -> None:
    """Render restrained score headline, score ring + 2x2 KPI grid, and question review."""
    try:
        details = db.get_attempt_details(attempt_id)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Read Error", f"Could not load Attempt #{attempt_id}: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if details is None:
        st.markdown(
            render_alert("error", "Attempt Not Found", f"Attempt #{attempt_id} could not be loaded."),
            unsafe_allow_html=True,
        )
        return

    tier = str(details["tier"])
    tier_kind = "valid" if tier == "Mastery" else ("live" if tier == "Proficient" else "warn")

    st.markdown(f"### {details['score']} / {details['total_questions']} correct")
    st.markdown(
        f'<div class="oa-pill-row" style="margin-bottom:12px;">'
        f"{render_status_pill(tier, kind=tier_kind)} "
        f"{render_status_pill(f'Attempt #{attempt_id}', kind='info')} "
        f"{render_status_pill(str(details['student_name']), kind='info')}</div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        render_results_summary(
            details["percentage"],
            tier,
            [
                render_kpi_card("Score", f"{details['score']}/{details['total_questions']}", accent="indigo"),
                render_kpi_card("Correct", str(details["correct"]), accent="mint"),
                render_kpi_card("Incorrect", str(details["incorrect"]), accent="rose"),
                render_kpi_card("Unanswered", str(details["unanswered"]), accent="amber"),
            ],
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_progress_bar(
            details["correct"],
            details["total_questions"],
            label="Accuracy Score",
        ),
        unsafe_allow_html=True,
    )

    r1_c1, r1_c2 = st.columns([1.25, 1.0], gap="medium")
    with r1_c1:
        md_report = scoring.build_review_markdown(details)
        st.download_button(
            "Download review report (.md)",
            data=md_report,
            file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            type="primary",
            key="arena_download_md_btn",
            width="stretch",
        )
    with r1_c2:
        st.button(
            "Open in History",
            key="arena_open_history_btn",
            width="stretch",
            on_click=_open_in_history,
            args=(attempt_id,),
        )

    r2_c1, r2_c2 = st.columns([1.25, 1.0], gap="medium")
    with r2_c1:
        st.button(
            "Retake quiz",
            key="arena_retake_btn",
            width="stretch",
            on_click=_retake_quiz,
            args=(quiz_id,),
        )
    with r2_c2:
        st.button(
            "Choose another quiz",
            key="arena_choose_other_btn",
            width="stretch",
            on_click=_choose_another_quiz,
            args=(quiz_id,),
        )

    st.divider()
    st.markdown("#### Question-by-Question Review")
    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All questions"
        )
    review_filter = st.segmented_control(
        "Review Filter",
        options=["All questions", "Incorrect only"],
        key="arena_review_filter",
        on_change=_keep_review_filter,
    )
    active_filter = review_filter or st.session_state.get(
        "_prev_arena_review_filter", "All questions"
    )

    items = list(details["per_question"])
    if active_filter == "Incorrect only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_alert(
                "valid",
                "Perfect Score — Zero Incorrect Items",
                "Every question was answered correctly. Switch to 'All questions' to inspect all rationales.",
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


def _ensure_view_mode_key() -> None:
    """Restore `arena_view_mode` from durable state right before mounting its widget."""
    if not st.session_state.get("arena_view_mode"):
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )


def _render_start_panel(quiz_lookup: dict[int, dict[str, Any]], quiz_ids: list[int]) -> None:
    """Render deliberate Arena start setup: quiz selector, metadata strip, fictional name, mode."""
    active_id = st.session_state.get("active_quiz_id")
    if st.session_state.get("arena_quiz_selector") not in quiz_lookup:
        st.session_state["arena_quiz_selector"] = (
            active_id if active_id in quiz_lookup else quiz_ids[0]
        )
    if "arena_student_name" not in st.session_state:
        st.session_state["arena_student_name"] = st.session_state.get(
            "_saved_student_name", "Aarav Sharma"
        )
    _ensure_view_mode_key()

    with st.container(border=True):
        selected_quiz_id = int(
            st.selectbox(
                "Select Quiz",
                options=quiz_ids,
                key="arena_quiz_selector",
                on_change=_sync_selected_quiz,
                format_func=lambda qid: (
                    f"Quiz #{qid} — {quiz_lookup[qid]['subject']} "
                    f"({quiz_lookup[qid]['difficulty']} · {quiz_lookup[qid]['question_count']} Qs)"
                ),
            )
        )
        st.session_state["active_quiz_id"] = selected_quiz_id

        # Reset transient UI state (never erasing saved answers of any quiz) when switching quizzes.
        if st.session_state.get("arena_loaded_quiz_id") != selected_quiz_id:
            st.session_state["arena_loaded_quiz_id"] = selected_quiz_id
            st.session_state["arena_q_index"] = 0
            st.session_state["arena_submitted_attempt_id"] = None
            st.session_state["arena_confirm_unanswered"] = False
            st.session_state["arena_submission_token"] = uuid4().hex

        meta = quiz_lookup[selected_quiz_id]
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Quiz ID", f"#{selected_quiz_id}", hint=str(meta["difficulty"]), accent="indigo"),
                    render_kpi_card("Subject", str(meta["subject"]), accent="mint"),
                    render_kpi_card("Topic", str(meta["topic"]), accent="slate"),
                    render_kpi_card("Questions", str(meta["question_count"]), accent="amber"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )

        c_name, c_mode = st.columns([1.25, 1.0], gap="large")
        with c_name:
            student_name_raw = st.text_input(
                "Student Name",
                key="arena_student_name",
                on_change=_sync_student_name,
                placeholder="2–60 characters",
            )
            st.caption("Sample student names (e.g., Aarav Sharma) are fictional for classroom demo use.")
        with c_mode:
            st.segmented_control(
                "View Mode",
                options=["Focus Mode", "Exam Sheet"],
                key="arena_view_mode",
                on_change=_keep_view_mode,
            )

        existing_answers = st.session_state.get("answers", {}).get(selected_quiz_id, {})
        answered_in_session = sum(
            1 for v in existing_answers.values() if v in ("A", "B", "C", "D")
        )
        if answered_in_session > 0:
            st.caption(
                f"In-session progress saved: {answered_in_session} / {meta['question_count']} answered."
            )

        begin_clicked = st.button(
            "Begin quiz",
            type="primary",
            key="arena_begin_btn",
            width="stretch",
        )

    if begin_clicked:
        cleaned_name, name_err = _validate_student_name(student_name_raw)
        if name_err or not cleaned_name:
            st.markdown(
                render_alert("error", "Invalid Student Name", name_err or "Invalid name."),
                unsafe_allow_html=True,
            )
            return
        st.session_state["_saved_student_name"] = cleaned_name
        st.session_state.setdefault("arena_started_quiz_ids", set()).add(selected_quiz_id)
        st.session_state["arena_confirm_unanswered"] = False
        if st.session_state.get("arena_submission_token") is None:
            st.session_state["arena_submission_token"] = uuid4().hex
        st.rerun()


def render() -> None:
    """Render Workspace 2 (Student Arena)."""
    st.markdown(
        render_page_header(
            title="Student Arena",
            subtitle="Attempt a saved quiz and review your performance.",
            eyebrow="STUDENT ARENA",
            pills_html=render_status_pill("FOCUS & EXAM SHEET", kind="live"),
        ),
        unsafe_allow_html=True,
    )

    try:
        quizzes = db.get_all_quizzes()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Read Error", f"Could not load quizzes: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not quizzes:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "warn",
                    "No Quizzes Found in Database",
                    "Generate a structured quiz or load sample quizzes to begin an assessment.",
                ),
                unsafe_allow_html=True,
            )
            e1, e2 = st.columns(2, gap="medium")
            with e1:
                st.button(
                    "Go to Generate",
                    type="primary",
                    key="arena_empty_studio_btn",
                    width="stretch",
                    on_click=_go_to_studio,
                )
            with e2:
                st.button(
                    "Load sample data",
                    key="arena_empty_seed_btn",
                    width="stretch",
                    on_click=_seed_from_arena,
                )
        return

    quiz_lookup = {int(q["quiz_id"]): q for q in quizzes}
    quiz_ids = list(quiz_lookup.keys())

    active_id = st.session_state.get("active_quiz_id")
    if active_id not in quiz_lookup:
        active_id = quiz_ids[0]
        st.session_state["active_quiz_id"] = active_id

    if st.session_state.get("arena_submission_token") is None:
        st.session_state["arena_submission_token"] = uuid4().hex

    submitted_id = st.session_state.get("arena_submitted_attempt_id")
    if submitted_id is not None:
        _render_results(int(submitted_id), int(active_id))
        return

    started_ids: set[int] = st.session_state.setdefault("arena_started_quiz_ids", set())
    if int(active_id) not in started_ids:
        _render_start_panel(quiz_lookup, quiz_ids)
        return

    selected_quiz_id = int(active_id)
    try:
        quiz_data = db.get_quiz_with_questions(selected_quiz_id)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Read Error", f"Could not load Quiz #{selected_quiz_id}: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not quiz_data or not quiz_data["questions"]:
        st.markdown(
            render_alert("error", "Quiz Has No Questions", "Return to setup and select another quiz."),
            unsafe_allow_html=True,
        )
        st.button(
            "Back to setup",
            key="arena_empty_back_btn",
            on_click=_back_to_setup,
            args=(selected_quiz_id,),
        )
        return

    questions: list[dict[str, Any]] = quiz_data["questions"]
    total_q = len(questions)
    quiz_answers: dict[int, str | None] = st.session_state.setdefault("answers", {}).setdefault(
        selected_quiz_id, {}
    )
    answered_count = sum(
        1 for q in questions if quiz_answers.get(int(q["question_id"])) in ("A", "B", "C", "D")
    )

    student_name_raw = str(st.session_state.get("_saved_student_name", "Aarav Sharma"))
    cleaned_name, name_err = _validate_student_name(student_name_raw)

    with st.container(border=True):
        st.markdown(
            f"**{quiz_data['subject']}** — {quiz_data['topic']}  \n"
            f"Difficulty: `{quiz_data['difficulty']}` · `{total_q}` Questions · "
            f"Student: **{cleaned_name or student_name_raw}**"
        )
        top_mode, top_back = st.columns([1.5, 1.0], gap="medium", vertical_alignment="bottom")
        with top_mode:
            _ensure_view_mode_key()
            view_mode_raw = st.segmented_control(
                "View Mode",
                options=["Focus Mode", "Exam Sheet"],
                key="arena_view_mode",
                on_change=_keep_view_mode,
            )
        with top_back:
            st.button(
                "Change quiz",
                key="arena_back_setup_btn",
                width="stretch",
                on_click=_back_to_setup,
                args=(selected_quiz_id,),
            )

    view_mode = view_mode_raw or st.session_state.get("_prev_arena_view_mode", "Focus Mode")

    st.markdown(
        render_progress_bar(
            answered_count,
            total_q,
            label=f"{answered_count} / {total_q} answered",
        ),
        unsafe_allow_html=True,
    )

    if view_mode == "Focus Mode":
        current_idx = max(0, min(int(st.session_state.get("arena_q_index", 0)), total_q - 1))
        st.session_state["arena_q_index"] = current_idx

        for row_start in range(0, total_q, 5):
            row_end = min(total_q, row_start + 5)
            chip_cols = st.columns(row_end - row_start, gap="small")
            for col_idx, idx in enumerate(range(row_start, row_end)):
                qid = int(questions[idx]["question_id"])
                marker = "✓" if quiz_answers.get(qid) in ("A", "B", "C", "D") else "•"
                with chip_cols[col_idx]:
                    st.button(
                        f"{idx + 1} {marker}",
                        key=f"arena_jump_{selected_quiz_id}_{idx}",
                        type="primary" if idx == current_idx else "secondary",
                        width="stretch",
                        on_click=_set_focus_index,
                        args=(idx,),
                    )

        _render_question_radio(
            selected_quiz_id,
            questions[current_idx],
            current_idx + 1,
            total_q,
            str(quiz_data["difficulty"]),
        )

        p_col, m_col, n_col = st.columns([1.0, 1.2, 1.0], gap="medium")
        with p_col:
            st.button(
                "← Previous",
                key="arena_prev_btn",
                disabled=(current_idx == 0),
                width="stretch",
                on_click=_set_focus_index,
                args=(max(0, current_idx - 1),),
            )
        with m_col:
            st.markdown(
                f'<div class="oa-mono" style="text-align:center;color:#A5B4C8;padding-top:8px;">'
                f"Question {current_idx + 1} of {total_q}</div>",
                unsafe_allow_html=True,
            )
        with n_col:
            st.button(
                "Next →",
                key="arena_next_btn",
                disabled=(current_idx >= total_q - 1),
                width="stretch",
                on_click=_set_focus_index,
                args=(min(total_q - 1, current_idx + 1),),
            )
    else:
        for idx, q in enumerate(questions, start=1):
            _render_question_radio(
                selected_quiz_id,
                q,
                idx,
                total_q,
                str(quiz_data["difficulty"]),
            )

    st.divider()

    if st.session_state.get("arena_confirm_unanswered"):
        unanswered_count = total_q - answered_count
        st.markdown(
            render_alert(
                "warn",
                "Confirm Partial Submission",
                f"{unanswered_count} unanswered — submit anyway or continue answering?",
            ),
            unsafe_allow_html=True,
        )
        c_yes, c_keep = st.columns(2, gap="medium")
        with c_yes:
            if st.button(
                "Submit anyway",
                type="primary",
                key="arena_confirm_submit_btn",
                width="stretch",
            ):
                if name_err or not cleaned_name:
                    st.markdown(
                        render_alert("error", "Invalid Student Name", name_err or "Invalid name."),
                        unsafe_allow_html=True,
                    )
                else:
                    _submit_once(selected_quiz_id, cleaned_name, quiz_answers)
        with c_keep:
            if st.button(
                "Continue answering",
                key="arena_keep_answering_btn",
                width="stretch",
            ):
                st.session_state["arena_confirm_unanswered"] = False
                st.rerun()
    else:
        if st.button(
            "Submit Quiz",
            type="primary",
            key="arena_submit_btn",
            width="stretch",
        ):
            if name_err or not cleaned_name:
                st.markdown(
                    render_alert("error", "Invalid Student Name", name_err or "Invalid name."),
                    unsafe_allow_html=True,
                )
            elif answered_count < total_q:
                st.session_state["arena_confirm_unanswered"] = True
                st.rerun()
            else:
                _submit_once(selected_quiz_id, cleaned_name, quiz_answers)

    submit_err = st.session_state.pop("arena_submit_error", None)
    if submit_err:
        st.markdown(
            render_alert("error", "Submission Error", str(submit_err)),
            unsafe_allow_html=True,
        )
