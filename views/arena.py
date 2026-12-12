"""Reusable Interactive Assessment Runner & Graded Review Engine.

Maintains student-isolated, quiz-isolated answers inside `st.session_state`
so answers never disappear when switching Focus Mode <-> Exam Sheet, never leak
across quizzes, and never leak across simulated student profiles.
"""

from __future__ import annotations

from collections.abc import Callable
import re
import sqlite3
from typing import Any
from uuid import uuid4

import streamlit as st

import db
import scoring
from styles import (
    render_alert,
    render_kpi_card,
    render_progress_bar,
    render_question_card,
    render_results_summary,
    render_review_card,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def get_student_quiz_answers(student_name: str, quiz_id: int) -> dict[int, str | None]:
    """Return isolated in-session answer map for `(student_name, quiz_id)`."""
    root = st.session_state.setdefault("student_answers", {})
    by_student = root.setdefault(student_name, {})
    return by_student.setdefault(int(quiz_id), {})


def clear_student_quiz_answers(student_name: str, quiz_id: int) -> None:
    """Clear only this `(student_name, quiz_id)` draft answers and widget radio state."""
    root = st.session_state.setdefault("student_answers", {})
    by_student = root.setdefault(student_name, {})
    by_student[int(quiz_id)] = {}
    prefix = f"arena_radio_{_slugify(student_name)}_{int(quiz_id)}_"
    for key in [k for k in st.session_state.keys() if str(k).startswith(prefix)]:
        del st.session_state[key]


def _keep_view_mode() -> None:
    if st.session_state.get("arena_view_mode") is None:
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )
    else:
        st.session_state["_prev_arena_view_mode"] = st.session_state["arena_view_mode"]


def _keep_review_filter() -> None:
    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All questions"
        )
    else:
        st.session_state["_prev_arena_review_filter"] = st.session_state["arena_review_filter"]


def _record_answer(student_name: str, quiz_id: int, question_id: int, radio_key: str) -> None:
    choice = st.session_state.get(radio_key)
    quiz_answers = get_student_quiz_answers(student_name, quiz_id)
    if choice in ("A", "B", "C", "D"):
        quiz_answers[int(question_id)] = choice
        st.session_state["arena_confirm_unanswered"] = False


def _set_focus_index(index: int) -> None:
    st.session_state["arena_q_index"] = index


def _ensure_view_mode_key() -> None:
    if not st.session_state.get("arena_view_mode"):
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )


def _render_question_radio(
    student_name: str,
    quiz_id: int,
    question: dict[str, Any],
    order_num: int,
    total: int,
    difficulty: str,
) -> None:
    """Render question card + option radios backed cleanly by student-isolated state."""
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
    quiz_answers = get_student_quiz_answers(student_name, quiz_id)
    saved_choice = quiz_answers.get(qid)
    selected_idx = options.index(saved_choice) if saved_choice in options else None
    radio_key = f"arena_radio_{_slugify(student_name)}_{quiz_id}_{qid}"

    with st.container(key=f"quiz_choice_{_slugify(student_name)}_{quiz_id}_{qid}"):
        st.radio(
            label=f"Question {order_num} choices",
            options=options,
            index=selected_idx,
            format_func=lambda opt: f"{opt}.  {question[f'option_{opt.lower()}']}",
            key=radio_key,
            on_change=_record_answer,
            args=(student_name, quiz_id, qid, radio_key),
            label_visibility="collapsed",
        )


def submit_attempt_once(
    quiz_id: int,
    student_name: str,
    answers_map: dict[int, str | None],
) -> int | None:
    """Persist attempt once per submission token to prevent duplicate submissions."""
    completed_tokens: set[str] = st.session_state.setdefault("arena_completed_tokens", set())
    token = st.session_state.get("arena_submission_token") or uuid4().hex
    if token in completed_tokens or st.session_state.get("arena_submitted_attempt_id") is not None:
        return st.session_state.get("arena_submitted_attempt_id")

    st.session_state["arena_submit_error"] = None
    try:
        attempt_id = db.save_attempt(quiz_id, student_name, answers_map)
    except (ValueError, sqlite3.Error) as exc:
        st.session_state["arena_submit_error"] = f"Could not save attempt: {exc}"
        return None

    completed_tokens.add(token)
    st.session_state["arena_submitted_attempt_id"] = attempt_id
    st.session_state["arena_confirm_unanswered"] = False
    clear_student_quiz_answers(student_name, quiz_id)
    return attempt_id


def render_attempt_results(
    attempt_id: int,
    *,
    show_actions: bool = True,
    on_retake: Callable[[], None] | None = None,
    on_back_dashboard: Callable[[], None] | None = None,
    on_choose_quiz: Callable[[], None] | None = None,
    filter_key: str = "arena_review_filter",
) -> None:
    """Render complete graded results visualization and question-by-question review."""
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
        f"{render_status_pill(details['quiz_code'], kind='live')} "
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

    md_report = scoring.build_review_markdown(details)
    if show_actions:
        r1_c1, r1_c2 = st.columns([1.25, 1.0], gap="medium")
        with r1_c1:
            st.download_button(
                "Download Review Report",
                data=md_report,
                file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
                mime="text/markdown",
                type="primary",
                key=f"{filter_key}_dl_md_btn",
                width="stretch",
            )
        with r1_c2:
            if on_back_dashboard is not None:
                st.button(
                    "Back to Student Dashboard",
                    key=f"{filter_key}_back_dash_btn",
                    width="stretch",
                    on_click=on_back_dashboard,
                )

        if on_retake is not None or on_choose_quiz is not None:
            r2_c1, r2_c2 = st.columns([1.25, 1.0], gap="medium")
            with r2_c1:
                if on_retake is not None:
                    st.button(
                        "Retake Quiz",
                        key=f"{filter_key}_retake_btn",
                        width="stretch",
                        on_click=on_retake,
                    )
            with r2_c2:
                if on_choose_quiz is not None:
                    st.button(
                        "Discover Other Quizzes",
                        key=f"{filter_key}_discover_btn",
                        width="stretch",
                        on_click=on_choose_quiz,
                    )
    else:
        st.download_button(
            "Download Review Report (.md)",
            data=md_report,
            file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            key=f"{filter_key}_single_dl_md_btn",
        )

    st.divider()
    st.markdown("#### Review Answers")

    prev_key = f"_prev_{filter_key}"
    if st.session_state.get(filter_key) is None:
        st.session_state[filter_key] = st.session_state.get(prev_key, "All questions")

    def _keep_local_filter() -> None:
        if st.session_state.get(filter_key) is None:
            st.session_state[filter_key] = st.session_state.get(prev_key, "All questions")
        else:
            st.session_state[prev_key] = st.session_state[filter_key]

    review_filter = st.segmented_control(
        "Filter Review",
        options=["All questions", "Incorrect only"],
        key=filter_key,
        on_change=_keep_local_filter,
    )
    active_filter = review_filter or st.session_state.get(prev_key, "All questions")

    items = list(details["per_question"])
    if active_filter == "Incorrect only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_alert(
                "valid",
                "Perfect Score — Zero Missed Questions",
                "Every question was answered correctly. Switch to 'All questions' to review explanations.",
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


def render_assessment_runner(
    quiz_data: dict[str, Any],
    student_name: str,
    *,
    on_submit_success: Callable[[int], None],
    on_back_to_instructions: Callable[[], None],
) -> None:
    """Render Focus Mode / Exam Sheet runner for an active quiz attempt."""
    selected_quiz_id = int(quiz_data["quiz_id"])
    questions: list[dict[str, Any]] = list(quiz_data["questions"])
    total_q = len(questions)
    quiz_answers = get_student_quiz_answers(student_name, selected_quiz_id)
    answered_count = sum(
        1 for q in questions if quiz_answers.get(int(q["question_id"])) in ("A", "B", "C", "D")
    )

    if st.session_state.get("arena_submission_token") is None:
        st.session_state["arena_submission_token"] = uuid4().hex

    with st.container(border=True):
        st.markdown(
            f"**{quiz_data['subject']}** — {quiz_data['topic']}  \n"
            f"Code: `{quiz_data['quiz_code']}` · Difficulty: `{quiz_data['difficulty']}` · "
            f"`{total_q}` Questions · Student: **{student_name}**"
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
                "Back to Instructions",
                key="arena_back_instructions_btn",
                width="stretch",
                on_click=on_back_to_instructions,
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
            student_name,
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
                student_name,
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
                f"{unanswered_count} unanswered — submit anyway or return to quiz?",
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
                attempt_id = submit_attempt_once(selected_quiz_id, student_name, quiz_answers)
                if attempt_id is not None:
                    on_submit_success(attempt_id)
                    st.rerun()
        with c_keep:
            if st.button(
                "Return to quiz",
                key="arena_keep_answering_btn",
                width="stretch",
            ):
                st.session_state["arena_confirm_unanswered"] = False
                st.rerun()
    else:
        if st.button(
            "Submit Assessment",
            type="primary",
            key="arena_submit_btn",
            width="stretch",
        ):
            if answered_count < total_q:
                st.session_state["arena_confirm_unanswered"] = True
                st.rerun()
            else:
                attempt_id = submit_attempt_once(selected_quiz_id, student_name, quiz_answers)
                if attempt_id is not None:
                    on_submit_success(attempt_id)
                    st.rerun()

    submit_err = st.session_state.pop("arena_submit_error", None)
    if submit_err:
        st.markdown(
            render_alert("error", "Submission Error", str(submit_err)),
            unsafe_allow_html=True,
        )
