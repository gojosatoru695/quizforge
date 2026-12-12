"""Workspace 2 — Student Assessment Arena (Focus Mode, Exam Sheet & Results)."""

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
    render_hero,
    render_kpi_card,
    render_progress_bar,
    render_question_card,
    render_review_card,
    render_score_ring,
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


def _keep_review_filter() -> None:
    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All Questions"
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


def _retake_quiz(quiz_id: int) -> None:
    answers_store = st.session_state.setdefault("answers", {})
    answers_store[quiz_id] = {}
    for key in [k for k in st.session_state.keys() if str(k).startswith(f"arena_radio_{quiz_id}_")]:
        del st.session_state[key]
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
    """Validate and normalize student name (2-60 chars, no control characters)."""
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
    """Render question header card + interactive option radios backed by session state."""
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
    """Render score ring, KPI Bento cards, accuracy bar, review cards, and actions."""
    details = db.get_attempt_details(attempt_id)
    if details is None:
        st.markdown(
            render_alert("error", "Attempt Not Found", f"Attempt #{attempt_id} could not be loaded."),
            unsafe_allow_html=True,
        )
        return

    tier = str(details["tier"])
    tier_kind = "valid" if tier == "Mastery" else ("live" if tier == "Proficient" else "warn")
    st.markdown("### Assessment Results")
    st.markdown(
        f'<div class="oa-pill-row" style="margin-bottom:12px;">'
        f"{render_status_pill(tier, kind=tier_kind)} "
        f"{render_status_pill(f'Attempt #{attempt_id}', kind='info')}</div>",
        unsafe_allow_html=True,
    )

    c_ring, c1, c2, c3, c4, c5 = st.columns([1.45, 0.9, 0.9, 0.85, 0.85, 0.95], gap="small")
    with c_ring:
        st.markdown(render_score_ring(details["percentage"], tier), unsafe_allow_html=True)
    with c1:
        st.markdown(
            render_kpi_card("Score", f"{details['score']}/{details['total_questions']}", accent="indigo"),
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            render_kpi_card("Percentage", f"{details['percentage']:.1f}%", accent=tier_kind),
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            render_kpi_card("Correct", str(details["correct"]), accent="mint"),
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            render_kpi_card("Incorrect", str(details["incorrect"]), accent="rose"),
            unsafe_allow_html=True,
        )
    with c5:
        st.markdown(
            render_kpi_card("Unanswered", str(details["unanswered"]), accent="amber"),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
    st.markdown(
        render_progress_bar(
            int(details["correct"]),
            int(details["total_questions"]),
            label=f"Accuracy · {details['correct']} of {details['total_questions']} correct",
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All Questions"
        )
    review_filter = st.segmented_control(
        "Review Filter",
        options=["All Questions", "Incorrect Only"],
        key="arena_review_filter",
        on_change=_keep_review_filter,
    )
    active_filter = review_filter or st.session_state.get(
        "_prev_arena_review_filter", "All Questions"
    )

    b1, b2, b3 = st.columns(3, gap="medium")
    with b1:
        md_report = scoring.build_review_markdown(details)
        st.download_button(
            "Download Review Report (.md)",
            data=md_report,
            file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            type="primary",
            key="arena_download_md_btn",
            width="stretch",
        )
    with b2:
        st.button(
            "Retake Quiz",
            key="arena_retake_btn",
            width="stretch",
            on_click=_retake_quiz,
            args=(quiz_id,),
        )
    with b3:
        st.button(
            "Open in History",
            key="arena_open_history_btn",
            width="stretch",
            on_click=_open_in_history,
            args=(attempt_id,),
        )

    items = list(details["per_question"])
    if active_filter == "Incorrect Only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_alert(
                "valid",
                "Perfect Score — Zero Incorrect Items",
                "Every question was answered correctly. Switch to 'All Questions' to inspect all rationales.",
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


def render() -> None:
    """Render Workspace 2 (Student Arena)."""
    st.markdown(
        render_hero(
            title="Student Assessment Arena",
            subtitle="Complete quizzes in distraction-free Focus Mode or Exam Sheet layout with persistent answers and instant mastery grading.",
            eyebrow="WORKSPACE 02 · STUDENT ARENA",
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
                    "Generate a structured quiz in the Studio or seed sample quizzes to begin an assessment.",
                ),
                unsafe_allow_html=True,
            )
            e1, e2 = st.columns(2, gap="medium")
            with e1:
                st.button(
                    "Go to Generate Studio",
                    type="primary",
                    key="arena_empty_studio_btn",
                    width="stretch",
                    on_click=_go_to_studio,
                )
            with e2:
                st.button(
                    "Seed Sample Data",
                    key="arena_empty_seed_btn",
                    width="stretch",
                    on_click=_seed_from_arena,
                )
        return

    quiz_lookup = {int(q["quiz_id"]): q for q in quizzes}
    quiz_ids = list(quiz_lookup.keys())

    # Preselect quiz launched from Studio when available, or first quiz otherwise.
    active_id = st.session_state.get("active_quiz_id")
    if st.session_state.get("arena_quiz_selector") not in quiz_lookup:
        st.session_state["arena_quiz_selector"] = (
            active_id if active_id in quiz_lookup else quiz_ids[0]
        )

    if st.session_state.get("arena_view_mode") is None:
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )

    with st.container(border=True):
        c_quiz, c_name, c_mode = st.columns([1.8, 1.0, 1.0], gap="medium")
        with c_quiz:
            selected_quiz_id = int(
                st.selectbox(
                    "Select Assessment",
                    options=quiz_ids,
                    key="arena_quiz_selector",
                    format_func=lambda qid: (
                        f"#{qid} · {quiz_lookup[qid]['subject']} · "
                        f"{quiz_lookup[qid]['topic']} · {quiz_lookup[qid]['difficulty']} · "
                        f"{quiz_lookup[qid]['question_count']} Qs"
                    ),
                )
            )
        with c_name:
            student_name_raw = st.text_input(
                "Student Name",
                key="arena_student_name",
                placeholder="2–60 characters",
            )
        with c_mode:
            view_mode_raw = st.segmented_control(
                "View Mode",
                options=["Focus Mode", "Exam Sheet"],
                key="arena_view_mode",
                on_change=_keep_view_mode,
            )

    view_mode = view_mode_raw or st.session_state.get("_prev_arena_view_mode", "Focus Mode")

    # Reset transient UI state (not other quizzes' saved answers) when switching quizzes.
    if st.session_state.get("arena_loaded_quiz_id") != selected_quiz_id:
        st.session_state["arena_loaded_quiz_id"] = selected_quiz_id
        st.session_state["active_quiz_id"] = selected_quiz_id
        st.session_state["arena_q_index"] = 0
        st.session_state["arena_submitted_attempt_id"] = None
        st.session_state["arena_confirm_unanswered"] = False
        st.session_state["arena_submission_token"] = uuid4().hex

    if st.session_state.get("arena_submission_token") is None:
        st.session_state["arena_submission_token"] = uuid4().hex

    submitted_id = st.session_state.get("arena_submitted_attempt_id")
    if submitted_id is not None:
        _render_results(int(submitted_id), selected_quiz_id)
        return

    quiz_data = db.get_quiz_with_questions(selected_quiz_id)
    if not quiz_data or not quiz_data["questions"]:
        st.markdown(
            render_alert("error", "Quiz Has No Questions", "Select another quiz from the list."),
            unsafe_allow_html=True,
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

        chip_cols = st.columns(total_q, gap="small")
        for idx, q in enumerate(questions):
            qid = int(q["question_id"])
            marker = "✓" if quiz_answers.get(qid) in ("A", "B", "C", "D") else "•"
            with chip_cols[idx]:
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
                f'<div class="oa-mono" style="text-align:center;color:#94A3B8;padding-top:8px;">'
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
    submit_err = st.session_state.pop("arena_submit_error", None)
    if submit_err:
        st.markdown(
            render_alert("error", "Submission Error", str(submit_err)),
            unsafe_allow_html=True,
        )
    cleaned_name, name_err = _validate_student_name(student_name_raw)

    if st.session_state.get("arena_confirm_unanswered"):
        unanswered_count = total_q - answered_count
        st.markdown(
            render_alert(
                "warn",
                "Confirm Partial Submission",
                f"{unanswered_count} unanswered — submit anyway or keep answering?",
            ),
            unsafe_allow_html=True,
        )
        c_yes, c_keep = st.columns(2, gap="medium")
        with c_yes:
            if st.button(
                "Submit Anyway",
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
                "Keep Answering",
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
