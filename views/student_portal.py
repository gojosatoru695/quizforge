"""Independent Student Portal (`Home`, `Discover Quizzes`, `My Assessments`, `My Results`, `Attempt History`, `My Progress`)."""

from __future__ import annotations

import html
import re
import sqlite3
from typing import Any
from uuid import uuid4

import streamlit as st

import db
import scoring
from services.adaptive_service import find_unseen_retake_alternatives
from services.misconception_service import build_student_study_report_markdown
from views import adaptive_arena
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_sidebar_brand,
    render_sidebar_profile_card,
    render_status_pill,
)
from views.arena import (
    clear_student_quiz_answers,
    get_student_quiz_answers,
    pause_student_quiz_timers,
    render_assessment_runner,
    render_attempt_results,
)

STUDENT_PROFILES: tuple[str, ...] = (
    "Aarav Sharma",
    "Meera Nair",
    "Rohan Verma",
    "Ananya Iyer",
    "Kabir Singh",
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug or "student"

STUDENT_NAV_ITEMS: tuple[tuple[str, str], ...] = (
    ("Home", "s_nav_home"),
    ("Discover Quizzes", "s_nav_discover"),
    ("Adaptive Practice", "s_nav_adaptive"),
    ("Daily 5", "s_nav_daily5"),
    ("My Assessments", "s_nav_assessments"),
    ("My Results", "s_nav_results"),
    ("Attempt History", "s_nav_history"),
    ("My Progress", "s_nav_progress"),
)


def _nav_student(workspace: str) -> None:
    if workspace != "My Assessments":
        pause_student_quiz_timers(str(st.session_state.get("current_student", "Aarav Sharma")))
    st.session_state["active_workspace"] = workspace
    st.session_state["workspace"] = workspace


def _switch_to_portal_gate() -> None:
    pause_student_quiz_timers(str(st.session_state.get("current_student", "Aarav Sharma")))
    st.session_state["active_role"] = None
    st.session_state["faculty_preview_mode"] = False
    st.session_state["arena_confirm_unanswered"] = False


def _switch_to_faculty_portal() -> None:
    pause_student_quiz_timers(str(st.session_state.get("current_student", "Aarav Sharma")))
    st.session_state["active_role"] = "faculty"
    st.session_state["active_workspace"] = "Overview"
    st.session_state["workspace"] = "Overview"
    st.session_state["faculty_preview_mode"] = False
    st.session_state["arena_confirm_unanswered"] = False


def _on_student_profile_change() -> None:
    """Switch active student cleanly and isolate transient UI/result state."""
    prev_student = str(st.session_state.get("current_student", "Aarav Sharma"))
    pause_student_quiz_timers(prev_student)
    chosen = st.session_state.get("student_profile_select")
    if chosen in STUDENT_PROFILES:
        st.session_state["current_student"] = chosen
    # Clear transient navigation/result state so another student's screen never persists.
    st.session_state["student_stage"] = "join"
    st.session_state["student_active_quiz_id"] = None
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex
    st.session_state["student_selected_attempt_id"] = None
    st.session_state["student_join_found_id"] = None


def _open_quiz_instructions(quiz_id: int) -> None:
    """Open Assessment Instructions cleanly for a published quiz."""
    pause_student_quiz_timers(str(st.session_state.get("current_student", "Aarav Sharma")))
    st.session_state["student_active_quiz_id"] = int(quiz_id)
    st.session_state["active_quiz_id"] = int(quiz_id)
    st.session_state["student_stage"] = "instructions"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex
    st.session_state["active_workspace"] = "My Assessments"
    st.session_state["workspace"] = "My Assessments"


def _resume_quiz_taking(quiz_id: int) -> None:
    """Resume an active in-session quiz attempt directly in the runner."""
    st.session_state["student_active_quiz_id"] = int(quiz_id)
    st.session_state["active_quiz_id"] = int(quiz_id)
    st.session_state["student_stage"] = "taking"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_unanswered"] = False
    if st.session_state.get("arena_submission_token") is None:
        st.session_state["arena_submission_token"] = uuid4().hex
    st.session_state["active_workspace"] = "My Assessments"
    st.session_state["workspace"] = "My Assessments"


def _inspect_student_attempt(attempt_id: int) -> None:
    st.session_state["student_selected_attempt_id"] = int(attempt_id)
    st.session_state["active_workspace"] = "My Results"
    st.session_state["workspace"] = "My Results"


def _begin_assessment(quiz_id: int) -> None:
    st.session_state["student_active_quiz_id"] = int(quiz_id)
    st.session_state["student_stage"] = "taking"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex


def _return_to_instructions() -> None:
    st.session_state["student_stage"] = "instructions"
    st.session_state["arena_confirm_unanswered"] = False


def _on_submit_complete(attempt_id: int) -> None:
    st.session_state["student_stage"] = "results"
    st.session_state["arena_submitted_attempt_id"] = int(attempt_id)
    st.session_state["student_selected_attempt_id"] = int(attempt_id)


def _retake_current_quiz(student_name: str, quiz_id: int) -> None:
    clear_student_quiz_answers(student_name, quiz_id)
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex
    st.session_state["student_stage"] = "taking"


def _render_student_sidebar(active_ws: str, current_student: str) -> None:
    """Render clean Student-only left sidebar navigation and simulated profile selector."""
    with st.sidebar:
        st.markdown(
            render_sidebar_brand("Student Assessment Portal"),
            unsafe_allow_html=True,
        )
        st.markdown('<div class="oa-nav-label">Student Portal</div>', unsafe_allow_html=True)
        with st.container(key="sidebar_nav_group"):
            for label, widget_key in STUDENT_NAV_ITEMS:
                st.button(
                    label,
                    key=widget_key,
                    type="primary" if active_ws == label else "secondary",
                    width="stretch",
                    on_click=_nav_student,
                    args=(label,),
                )

        st.divider()
        st.markdown(
            render_sidebar_profile_card(
                current_student,
                "STUDENT PROFILE (DEMO)",
                "Simulated learner — isolated answers & scores",
            ),
            unsafe_allow_html=True,
        )
        if st.session_state.get("student_profile_select") not in STUDENT_PROFILES:
            st.session_state["student_profile_select"] = current_student
        st.selectbox(
            "Switch Demo Student",
            options=list(STUDENT_PROFILES),
            key="student_profile_select",
            on_change=_on_student_profile_change,
        )

        if st.session_state.get("faculty_preview_mode"):
            st.button(
                "Back to Faculty Portal",
                key="student_back_faculty_preview_btn",
                type="primary",
                width="stretch",
                on_click=_switch_to_faculty_portal,
            )

        st.button(
            "Switch Portal",
            key="student_switch_portal_btn",
            width="stretch",
            on_click=_switch_to_portal_gate,
        )


def _render_home(student_name: str) -> None:
    """4A. Student Home scoped strictly to the active student profile."""
    st.markdown(
        render_page_header(
            title=f"Welcome back, {student_name}",
            subtitle="Track your completed assessments, discover published quizzes, and continue revision.",
            eyebrow="STUDENT HOME",
            pills_html=(
                f"{render_status_pill('Fictional Demo Profile', kind='valid')} "
                + (
                    render_status_pill("Faculty Preview Mode", kind="live")
                    if st.session_state.get("faculty_preview_mode")
                    else ""
                )
            ),
        ),
        unsafe_allow_html=True,
    )

    try:
        summary = db.get_student_summary(student_name)
        my_attempts = db.get_student_attempts(student_name)
        quizzes = db.get_published_quizzes()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Dashboard Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Quizzes Available", str(summary["quizzes_available"]), accent="indigo"),
                render_kpi_card("Completed Attempts", str(summary["completed_attempts"]), accent="mint"),
                render_kpi_card(
                    "Average Score",
                    f"{summary['avg_percentage']:.1f}%",
                    hint=f"Best: {summary['best_percentage']:.1f}%" if summary["completed_attempts"] else "No attempts yet",
                    accent="live",
                ),
                render_kpi_card(
                    "Strongest Subject",
                    str(summary["best_subject"]),
                    hint=f"Avg {summary['best_subject_avg']:.1f}%" if summary["completed_attempts"] else "Take a quiz to unlock",
                    accent="amber",
                ),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        st.button(
            "Discover Quizzes",
            key="student_home_discover_btn",
            type="primary",
            width="stretch",
            on_click=_nav_student,
            args=("Discover Quizzes",),
        )
    with c2:
        st.button(
            "Adaptive Practice",
            key="student_home_adaptive_btn",
            width="stretch",
            on_click=_nav_student,
            args=("Adaptive Practice",),
        )
    with c3:
        due_cnt = len(db.get_due_daily5_items(student_name, limit=5))
        st.button(
            f"Daily 5 ({due_cnt} due)" if due_cnt else "Daily 5 Review",
            key="student_home_daily5_btn",
            width="stretch",
            on_click=_nav_student,
            args=("Daily 5",),
        )
    with c4:
        st.button(
            "Join Quiz by Code",
            key="student_home_join_btn",
            width="stretch",
            on_click=_nav_student,
            args=("My Assessments",),
        )

    st.divider()
    col_recent, col_avail = st.columns([1.15, 1.0], gap="large")

    with col_recent:
        st.markdown("### Your Recent Results")
        if not my_attempts:
            st.markdown(
                render_alert(
                    "info",
                    "No Completed Assessments Yet",
                    f"{student_name} has no saved attempts yet. Pick any published quiz to get started.",
                ),
                unsafe_allow_html=True,
            )
        else:
            for att in my_attempts[:5]:
                aid = int(att["attempt_id"])
                with st.container(border=True):
                    r_a, r_b = st.columns([1.8, 1.0], vertical_alignment="center")
                    with r_a:
                        st.markdown(
                            f"**{att['subject']}** — {att['topic']}  \n"
                            f"`{att['quiz_code']}` · Score: **{att['score']}/{att['total_questions']} "
                            f"({att['percentage']:.1f}%)** · *{att['tier']}* · {att['attempted_at_local']}"
                        )
                    with r_b:
                        st.button(
                            "View Result",
                            key=f"s_home_view_att_{aid}",
                            width="stretch",
                            on_click=_inspect_student_attempt,
                            args=(aid,),
                        )

    with col_avail:
        st.markdown("### Available Assessments")
        if not quizzes:
            st.markdown(
                render_alert(
                    "warn",
                    "No Assessments Published",
                    "No assessments are currently available. Create and publish one in the Faculty Portal.",
                ),
                unsafe_allow_html=True,
            )
        else:
            for q in quizzes[:5]:
                qid = int(q["quiz_id"])
                with st.container(border=True):
                    q_a, q_b = st.columns([1.7, 1.0], vertical_alignment="center")
                    with q_a:
                        st.markdown(
                            f"**{q['subject']}** — {q['topic']}  \n"
                            f"`{q['quiz_code']}` · {q['difficulty']} · {q['question_count']} Qs"
                        )
                    with q_b:
                        st.button(
                            "Start Quiz",
                            key=f"s_home_start_q_{qid}",
                            width="stretch",
                            on_click=_open_quiz_instructions,
                            args=(qid,),
                        )


def _render_discover(student_name: str) -> None:
    """4B. Discover Quizzes catalog with search, subject/difficulty filter, and quiz codes."""
    st.markdown(
        render_page_header(
            title="Discover Quizzes",
            subtitle="Browse faculty-published assessments by subject, difficulty, or join code.",
            eyebrow="ASSESSMENT CATALOG",
            pills_html=render_status_pill(f"Student: {student_name}", kind="info"),
        ),
        unsafe_allow_html=True,
    )

    try:
        quizzes = db.get_published_quizzes()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Catalog Error", f"Could not load quizzes: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not quizzes:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "warn",
                    "No Assessments Available",
                    "No assessments are currently available.",
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Switch to Faculty Portal",
                key="discover_empty_faculty_btn",
                type="primary",
                on_click=_switch_to_faculty_portal,
            )
        return

    with st.container(border=True):
        f1, f2, f3 = st.columns([1.6, 1.1, 0.9], gap="medium")
        with f1:
            query = st.text_input(
                "Search Subject, Topic or Code",
                key="discover_search",
                placeholder="e.g., Python, Deadlocks, QF-00001",
            )
        with f2:
            subj_opts = ["All subjects"] + sorted({str(q["subject"]) for q in quizzes})
            subj_sel = st.selectbox("Subject", options=subj_opts, key="discover_subject")
        with f3:
            diff_sel = st.selectbox("Difficulty", options=["All", "Easy", "Medium"], key="discover_difficulty")

    q_norm = query.strip().lower()
    filtered = [
        q
        for q in quizzes
        if (subj_sel == "All subjects" or q["subject"] == subj_sel)
        and (diff_sel == "All" or q["difficulty"] == diff_sel)
        and (
            not q_norm
            or q_norm in str(q["subject"]).lower()
            or q_norm in str(q["topic"]).lower()
            or q_norm in str(q["quiz_code"]).lower()
        )
    ]

    if not filtered:
        st.markdown(
            render_alert("info", "No Matching Quizzes", "Try clearing your search text or filter."),
            unsafe_allow_html=True,
        )
        return

    st.caption(f"Showing {len(filtered)} published assessment(s).")
    for q in filtered:
        qid = int(q["quiz_id"])
        diff_pill = render_status_pill(q["difficulty"], kind="valid" if q["difficulty"] == "Easy" else "warn")
        with st.container(border=True):
            c_left, c_right = st.columns([2.2, 0.9], vertical_alignment="center")
            with c_left:
                desc = f"\n\n_{html.escape(q['description'])}_" if q.get("description") else ""
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:6px;">'
                    f'<span class="oa-code-chip">{html.escape(q["quiz_code"])}</span> '
                    f"{diff_pill} "
                    f"{render_status_pill(f'{q['question_count']} Questions', kind='info')}</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(f"**{q['subject']}** — {q['topic']}{desc}")
            with c_right:
                st.button(
                    "Start Quiz",
                    key=f"discover_start_{qid}",
                    type="primary",
                    width="stretch",
                    on_click=_open_quiz_instructions,
                    args=(qid,),
                )


def _render_my_assessments(student_name: str) -> None:
    """4C–4F. Join Quiz by Code -> Assessment Instructions -> Focus/Exam Runner -> Results."""
    st.markdown(
        render_page_header(
            title="My Assessments",
            subtitle="Join a quiz using its code, review instructions, and complete your assessment.",
            eyebrow="ASSESSMENT WORKSPACE",
            pills_html=render_status_pill(f"Student: {student_name}", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    stage = st.session_state.get("student_stage", "join")
    active_qid = st.session_state.get("student_active_quiz_id")

    if stage == "results" and st.session_state.get("arena_submitted_attempt_id") is not None:
        attempt_id = int(st.session_state["arena_submitted_attempt_id"])
        quiz_id = int(active_qid or 0)
        render_attempt_results(
            attempt_id,
            show_actions=True,
            on_retake=(lambda: _retake_current_quiz(student_name, quiz_id)) if quiz_id else None,
            on_back_dashboard=lambda: _nav_student("Home"),
            on_choose_quiz=lambda: _nav_student("Discover Quizzes"),
            filter_key="arena_review_filter",
        )
        return

    if stage in ("instructions", "taking") and active_qid is not None:
        try:
            quiz_data = db.get_quiz_with_questions(int(active_qid), published_only=True)
        except sqlite3.Error as exc:
            st.markdown(
                render_alert("error", "Load Failed", f"Could not load Quiz #{active_qid}: {exc}"),
                unsafe_allow_html=True,
            )
            return

        if quiz_data is None or not quiz_data["questions"]:
            st.markdown(
                render_alert("error", "Quiz Unavailable", "Selected assessment could not be found in the database."),
                unsafe_allow_html=True,
            )
            st.session_state["student_stage"] = "join"
            return

        if stage == "instructions":
            diff_kind = "valid" if quiz_data["difficulty"] == "Easy" else "warn"
            with st.container(border=True):
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:10px;">'
                    f'<span class="oa-code-chip">{html.escape(quiz_data["quiz_code"])}</span> '
                    f"{render_status_pill(quiz_data['difficulty'], kind=diff_kind)} "
                    f"{render_status_pill(f'{quiz_data['question_count']} Questions', kind='info')}</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(f"### {quiz_data['subject']} — {quiz_data['topic']}")
                if quiz_data.get("description"):
                    st.write(quiz_data["description"])

                st.markdown(
                    render_kpi_grid(
                        [
                            render_kpi_card("Student (Demo)", student_name, accent="indigo"),
                            render_kpi_card("Questions", str(quiz_data["question_count"]), accent="mint"),
                            render_kpi_card("Difficulty", str(quiz_data["difficulty"]), accent="amber"),
                        ]
                    ),
                    unsafe_allow_html=True,
                )

                st.markdown(
                    "**Assessment Instructions:**\n"
                    "- Switch freely between **Focus Mode** (one question at a time) and **Exam Sheet** (all questions) without losing selections.\n"
                    "- Unanswered questions trigger a confirmation prompt before final submission.\n"
                    "- Optional **Confidence** tags (`Guess`, `Sure`, `Certain`) and Focus-mode active time are saved strictly as formative learning signals.\n"
                    "- Correct answers and explanations appear strictly after submission."
                )

                hints_enabled = bool(quiz_data.get("hints_enabled", True))
                credit_preset = str(quiz_data.get("credit_preset") or "standard")
                if hints_enabled:
                    sched = scoring.get_credit_schedule(credit_preset)
                    w = sched["weights"]
                    st.markdown(
                        render_alert(
                            "info",
                            f"Hint Ladder Enabled · {sched['label']}",
                            f"Each question offers up to **3 progressive rungs** (Concept Nudge `{w[1]:.2f}×`, Source Passage `{w[2]:.2f}×`, Elimination Help `{w[3]:.2f}×`; unassisted `{w[0]:.2f}×`; wrong/blank `0.00`). Only the **highest rung opened** per question counts (penalties never stack), and **Raw Score** stays separate from **Hint-Adjusted Score**.",
                        ),
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        render_alert(
                            "info",
                            "Hint Ladder Disabled",
                            "Hints are turned off by faculty for this assessment; scoring follows raw accuracy directly.",
                        ),
                        unsafe_allow_html=True,
                    )

                in_prog = sum(
                    1
                    for v in get_student_quiz_answers(student_name, int(active_qid)).values()
                    if v in ("A", "B", "C", "D")
                )
                if in_prog > 0:
                    st.caption(f"Saved in-session progress: {in_prog} / {quiz_data['question_count']} answered.")

                # Smart Retake Notice: prefer unseen approved variants if this quiz was already attempted
                already_taken = any(
                    int(a["quiz_id"]) == int(active_qid)
                    for a in db.get_student_attempts(student_name)
                )
                if already_taken:
                    alt_info = find_unseen_retake_alternatives(student_name, int(active_qid))
                    st.markdown(
                        render_alert(
                            "info",
                            "Retake Options",
                            str(alt_info["message"]),
                        ),
                        unsafe_allow_html=True,
                    )
                    if alt_info["has_alternatives"]:
                        st.button(
                            f"Practice Fresh Unseen {quiz_data['subject']} Variants (Adaptive) →",
                            key=f"instr_fresh_alt_{active_qid}",
                            width="stretch",
                            on_click=lambda s=str(quiz_data["subject"]), t=str(quiz_data["topic"]): (
                                st.session_state.update(
                                    {
                                        "adaptive_preselect_subject": s,
                                        "adaptive_preselect_concepts": [t],
                                    }
                                ),
                                _nav_student("Adaptive Practice"),
                            ),
                        )

                b_start, b_back = st.columns([1.4, 0.9], gap="medium")
                with b_start:
                    st.button(
                        "Resume Assessment" if in_prog > 0 else "Start Assessment",
                        key="instructions_start_btn",
                        type="primary",
                        width="stretch",
                        on_click=_begin_assessment,
                        args=(int(active_qid),),
                    )
                with b_back:
                    st.button(
                        "Back to Discover Quizzes",
                        key="instructions_back_btn",
                        width="stretch",
                        on_click=_nav_student,
                        args=("Discover Quizzes",),
                    )
            return

        # stage == "taking"
        render_assessment_runner(
            quiz_data,
            student_name,
            on_submit_success=_on_submit_complete,
            on_back_to_instructions=_return_to_instructions,
        )
        return

    # Default substate ("join"): Join Quiz by Code + In-progress drafts
    with st.container(border=True):
        st.markdown("### Join Quiz by Code")
        st.caption("Enter an assessment code generated by Faculty (e.g., `QF-00001`).")
        jc1, jc2 = st.columns([1.6, 0.8], gap="medium", vertical_alignment="bottom")
        with jc1:
            raw_code = st.text_input(
                "Enter Quiz Code",
                key="student_join_code_input",
                placeholder="QF-00001",
            )
        with jc2:
            find_clicked = st.button(
                "Validate Code",
                key="student_join_validate_btn",
                type="primary",
                width="stretch",
            )

        if find_clicked:
            parsed_id = db.parse_quiz_code(raw_code)
            if parsed_id is None:
                st.session_state["student_join_found_id"] = None
                st.session_state["student_join_error"] = (
                    "Invalid code format. Enter a code such as `QF-00001` or a positive numeric quiz ID."
                )
            else:
                found = db.get_quiz_with_questions(parsed_id, published_only=True)
                if found is None or not found["questions"]:
                    st.session_state["student_join_found_id"] = None
                    st.session_state["student_join_error"] = (
                        f"No published assessment matches code `{raw_code.strip()}`."
                    )
                else:
                    st.session_state["student_join_found_id"] = parsed_id
                    st.session_state["student_join_error"] = None

        join_err = st.session_state.get("student_join_error")
        if join_err:
            st.markdown(
                render_alert("error", "Quiz Code Not Found", str(join_err)),
                unsafe_allow_html=True,
            )

        found_id = st.session_state.get("student_join_found_id")
        if found_id is not None:
            matched = db.get_quiz_with_questions(int(found_id), published_only=True)
            if matched is not None:
                st.markdown(
                    render_alert(
                        "valid",
                        f"Assessment Verified · {matched['quiz_code']}",
                        f"{matched['subject']} — {matched['topic']} ({matched['difficulty']} · {matched['question_count']} Questions)",
                    ),
                    unsafe_allow_html=True,
                )
                st.button(
                    "Continue to Assessment Instructions",
                    key="student_join_continue_btn",
                    type="primary",
                    width="stretch",
                    on_click=_open_quiz_instructions,
                    args=(int(found_id),),
                )

    # Show any in-progress drafts stored exclusively for this student profile.
    student_drafts = st.session_state.get("student_answers", {}).get(student_name, {})
    in_progress_ids = [
        qid
        for qid, amap in student_drafts.items()
        if any(v in ("A", "B", "C", "D") for v in amap.values())
    ]
    if in_progress_ids:
        st.markdown("### In-Progress Assessments")
        for qid in in_progress_ids:
            qdata = db.get_quiz_with_questions(int(qid), published_only=True)
            if not qdata:
                continue
            answered_n = sum(1 for v in student_drafts[qid].values() if v in ("A", "B", "C", "D"))
            with st.container(border=True):
                c1, c2 = st.columns([2.0, 1.0], vertical_alignment="center")
                with c1:
                    st.markdown(
                        f"**{qdata['subject']}** — {qdata['topic']} (`{qdata['quiz_code']}`)  \n"
                        f"Progress: **{answered_n} / {qdata['question_count']} answered**"
                    )
                with c2:
                    st.button(
                        "Resume Assessment",
                        key=f"resume_in_prog_{qid}",
                        type="primary",
                        width="stretch",
                        on_click=_resume_quiz_taking,
                        args=(int(qid),),
                    )


def _render_my_results(student_name: str) -> None:
    """4F/4G. Latest or selected completed assessment results scoped to active student."""
    st.markdown(
        render_page_header(
            title="My Results",
            subtitle=f"Detailed graded feedback and review breakdowns for {student_name}.",
            eyebrow="STUDENT RESULTS",
            pills_html=render_status_pill(student_name, kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    try:
        my_attempts = db.get_student_attempts(student_name)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Error", f"Could not load results: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not my_attempts:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "No Results Yet",
                    f"{student_name} has not submitted any assessments yet.",
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Discover Quizzes",
                key="my_results_empty_discover_btn",
                type="primary",
                on_click=_nav_student,
                args=("Discover Quizzes",),
            )
        return

    attempt_lookup = {int(a["attempt_id"]): a for a in my_attempts}
    attempt_ids = list(attempt_lookup.keys())
    pref = st.session_state.get("student_selected_attempt_id")
    if st.session_state.get("student_results_select") not in attempt_lookup:
        st.session_state["student_results_select"] = (
            pref if pref in attempt_lookup else attempt_ids[0]
        )

    selected_aid = int(
        st.selectbox(
            "Select Completed Attempt",
            options=attempt_ids,
            key="student_results_select",
            format_func=lambda aid: (
                f"#{aid} · {attempt_lookup[aid]['subject']} — {attempt_lookup[aid]['topic']} "
                f"({attempt_lookup[aid]['score']}/{attempt_lookup[aid]['total_questions']} · "
                f"{attempt_lookup[aid]['percentage']:.1f}%)"
            ),
        )
    )
    st.session_state["student_selected_attempt_id"] = selected_aid
    quiz_id = int(attempt_lookup[selected_aid]["quiz_id"])

    rc_top1, rc_top2 = st.columns([2.0, 0.9], vertical_alignment="center")
    with rc_top1:
        st.caption(f"Reviewing Attempt #{selected_aid} · Only your own submissions are visible here.")
    with rc_top2:
        st.button(
            "Open Study Report →",
            key="my_results_study_report_btn",
            width="stretch",
            on_click=_nav_student,
            args=("My Progress",),
        )

    render_attempt_results(
        selected_aid,
        show_actions=True,
        on_retake=lambda: (
            _retake_current_quiz(student_name, quiz_id),
            _nav_student("My Assessments"),
        ),
        on_back_dashboard=lambda: _nav_student("Home"),
        on_choose_quiz=lambda: _nav_student("Discover Quizzes"),
        filter_key="student_results_review_filter",
    )


def _render_attempt_history(student_name: str) -> None:
    """4G. Student-isolated attempt history table with filtering & review inspection."""
    st.markdown(
        render_page_header(
            title="Attempt History",
            subtitle=f"Past assessment submissions recorded under {student_name}.",
            eyebrow="PERSONAL LEDGER",
            pills_html=render_status_pill(student_name, kind="info"),
        ),
        unsafe_allow_html=True,
    )

    try:
        attempts = db.get_student_attempts(student_name)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "History Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if not attempts:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "No Attempt History",
                    f"Complete an assessment as {student_name} to build your attempt history.",
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Discover Quizzes",
                key="s_hist_empty_btn",
                type="primary",
                on_click=_nav_student,
                args=("Discover Quizzes",),
            )
        return

    subjects = ["All subjects"] + sorted({str(a["subject"]) for a in attempts})
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        subj_filt = st.selectbox("Filter by Subject", options=subjects, key="s_hist_subject")
    with c2:
        diff_filt = st.selectbox("Filter by Difficulty", options=["All", "Easy", "Medium"], key="s_hist_diff")

    filtered = [
        a
        for a in attempts
        if (subj_filt == "All subjects" or a["subject"] == subj_filt)
        and (diff_filt == "All" or a["difficulty"] == diff_filt)
    ]

    if not filtered:
        st.markdown(
            render_alert("info", "No Matching Attempts", "Reset Subject or Difficulty filters above."),
            unsafe_allow_html=True,
        )
        return

    rows = [
        {
            "attempt_id": int(a["attempt_id"]),
            "quiz_code": a["quiz_code"],
            "subject": a["subject"],
            "topic": a["topic"],
            "score": f"{a['score']}/{a['total_questions']}",
            "percentage": float(a["percentage"]),
            "tier": a["tier"],
            "attempted_at": a["attempted_at_local"],
        }
        for a in filtered
    ]
    st.dataframe(
        rows,
        width="stretch",
        hide_index=True,
        column_config={
            "attempt_id": st.column_config.NumberColumn("Attempt", format="#%d", width="small"),
            "quiz_code": st.column_config.TextColumn("Code", width="small"),
            "subject": st.column_config.TextColumn("Subject"),
            "topic": st.column_config.TextColumn("Topic"),
            "score": st.column_config.TextColumn("Score", width="small"),
            "percentage": st.column_config.ProgressColumn("Accuracy", min_value=0.0, max_value=100.0, format="%.1f%%"),
            "tier": st.column_config.TextColumn("Tier"),
            "attempted_at": st.column_config.TextColumn("Date"),
        },
    )

    lookup = {int(a["attempt_id"]): a for a in filtered}
    ids = list(lookup.keys())
    if st.session_state.get("s_hist_inspect_select") not in lookup:
        st.session_state["s_hist_inspect_select"] = ids[0]

    chosen_id = int(
        st.selectbox(
            "Open Previous Attempt Review",
            options=ids,
            key="s_hist_inspect_select",
            format_func=lambda aid: (
                f"#{aid} · {lookup[aid]['quiz_code']} · {lookup[aid]['subject']} "
                f"({lookup[aid]['score']}/{lookup[aid]['total_questions']} · {lookup[aid]['percentage']:.1f}%)"
            ),
        )
    )
    render_attempt_results(chosen_id, show_actions=False, filter_key="s_hist_review_filter")


def _render_progress(student_name: str) -> None:
    """4G. Personal academic analytics, subject mastery, improvement & revision topics."""
    st.markdown(
        render_page_header(
            title="My Progress",
            subtitle=f"Subject-wise mastery, attempt progression, and revision recommendations for {student_name}.",
            eyebrow="LEARNING PROGRESS",
            pills_html=render_status_pill(student_name, kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    try:
        summary = db.get_student_summary(student_name)
        subj_perf = db.get_subject_performance(student_name=student_name)
        attempts = db.get_student_attempts(student_name)
        rev_topics = db.get_student_revision_topics(student_name=student_name)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Analytics Unavailable", f"Database read failed: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if summary["completed_attempts"] == 0:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "Progress Unlocks After Your First Submission",
                    f"{student_name} has 0 recorded attempts. Complete an assessment to populate mastery analytics.",
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Discover Quizzes",
                key="s_prog_empty_btn",
                type="primary",
                on_click=_nav_student,
                args=("Discover Quizzes",),
            )
        return

    chronological = list(reversed(attempts))
    delta = (
        round(float(chronological[-1]["percentage"]) - float(chronological[0]["percentage"]), 1)
        if len(chronological) >= 2
        else 0.0
    )
    delta_label = f"{delta:+.1f}% since 1st" if len(chronological) >= 2 else "First attempt"

    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Average Performance", f"{summary['avg_percentage']:.1f}%", hint=delta_label, accent="indigo"),
                render_kpi_card("Best Performing Subject", str(summary["best_subject"]), hint=f"Avg {summary['best_subject_avg']:.1f}%", accent="mint"),
                render_kpi_card("Highest Score", f"{summary['best_percentage']:.1f}%", accent="live"),
                render_kpi_card("Completed Attempts", str(summary["completed_attempts"]), accent="amber"),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )

    col_subj, col_trend = st.columns(2, gap="large")
    with col_subj:
        st.markdown("### Subject-Wise Performance")
        st.dataframe(
            subj_perf,
            width="stretch",
            hide_index=True,
            column_config={
                "subject": st.column_config.TextColumn("Subject"),
                "attempt_count": st.column_config.NumberColumn("Attempts", width="small"),
                "avg_percentage": st.column_config.ProgressColumn("Avg %", min_value=0.0, max_value=100.0, format="%.1f%%"),
                "best_percentage": st.column_config.NumberColumn("Best %", format="%.1f%%"),
                "lowest_percentage": st.column_config.NumberColumn("Low %", format="%.1f%%"),
            },
        )

    with col_trend:
        st.markdown("### Improvement Over Time")
        trend_rows = [
            {
                "seq": idx,
                "quiz_code": a["quiz_code"],
                "subject": a["subject"],
                "percentage": float(a["percentage"]),
                "tier": a["tier"],
            }
            for idx, a in enumerate(chronological, start=1)
        ]
        st.dataframe(
            trend_rows,
            width="stretch",
            hide_index=True,
            column_config={
                "seq": st.column_config.NumberColumn("#", width="small"),
                "quiz_code": st.column_config.TextColumn("Code", width="small"),
                "subject": st.column_config.TextColumn("Subject"),
                "percentage": st.column_config.ProgressColumn("Score %", min_value=0.0, max_value=100.0, format="%.1f%%"),
                "tier": st.column_config.TextColumn("Tier"),
            },
        )

    st.divider()
    st.markdown("### Topics Requiring Revision")
    if not rev_topics:
        st.markdown(
            render_alert(
                "valid",
                "Zero Missed Topics",
                f"{student_name} has answered every attempted question correctly so far!",
            ),
            unsafe_allow_html=True,
        )
    else:
        for item in rev_topics:
            qid = int(item["quiz_id"])
            with st.container(border=True):
                rc1, rc2 = st.columns([2.0, 0.9], vertical_alignment="center")
                with rc1:
                    st.markdown(
                        f"**{item['subject']}** — {item['topic']} (`{item['quiz_code']}` · {item['difficulty']})  \n"
                        f"Missed / unanswered items recorded: **{item['missed_questions']}**"
                    )
                with rc2:
                    st.button(
                        "Practice Again",
                        key=f"rev_practice_{qid}",
                        width="stretch",
                        on_click=_open_quiz_instructions,
                        args=(qid,),
                    )

    st.divider()
    st.markdown("### Personal Study Report (Grounded Guidance)")
    try:
        study_snap = db.get_student_study_snapshot(student_name)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Study Report Unavailable", f"Could not load study summary: {exc}"),
            unsafe_allow_html=True,
        )
        return

    st.caption(
        f"Sample size: **{study_snap['attempt_count']} attempt(s)** ({study_snap['answered_count']} answered response(s)) · "
        f"Latest activity: **{study_snap['latest_attempt_at'] or 'N/A'}**. "
        "Instructional guidance from your own recorded responses only — never fixed ability claims."
    )

    col_st, col_wk = st.columns(2, gap="large")
    with col_st:
        with st.container(border=True):
            st.markdown("#### Observed Strengths")
            if study_snap["strengths"]:
                for item in study_snap["strengths"]:
                    st.markdown(
                        f"- **{item['subject']} · {item['concept']}** — "
                        f"{item['accuracy_pct']:.1f}% ({item['correct']}/{item['total']} correct)"
                    )
            else:
                st.caption("Complete more items at >= 75% accuracy to highlight concept strengths.")

    with col_wk:
        with st.container(border=True):
            st.markdown("#### Concepts to Revisit")
            if study_snap["concepts_to_revisit"]:
                for item in study_snap["concepts_to_revisit"]:
                    st.markdown(
                        f"- **{item['subject']} · {item['concept']}** — "
                        f"{item['accuracy_pct']:.1f}% ({item['missed']} missed/unanswered)"
                    )
            else:
                st.caption("No weak concept areas detected yet.")

    if study_snap["repeated_misconceptions"]:
        with st.container(border=True):
            st.markdown("#### Repeated Verified Misconceptions")
            for m in study_snap["repeated_misconceptions"]:
                st.markdown(
                    f"- `{m['misconception_label']}` — seen **{m['occurrences']}x** ({', '.join(m['subjects'])})"
                )
                if m.get("sample_correction"):
                    st.caption(f"Correction: {m['sample_correction']}")

    if study_snap["reading_pointers"] or study_snap["due_daily5"] or study_snap["practice_quizzes"]:
        col_rp, col_pq = st.columns(2, gap="large")
        with col_rp:
            with st.container(border=True):
                st.markdown("#### Source-Linked Reading Pointers")
                if study_snap["reading_pointers"]:
                    for rp in study_snap["reading_pointers"]:
                        loc = f" ({rp['source_locator']})" if rp.get("source_locator") else ""
                        st.markdown(f"- **{rp['original_filename']}{loc}** — {rp['subject']} / {rp['concept']}")
                        st.caption(f"\"{rp['quote']}\"")
                else:
                    st.caption("Upload/link Course Brain materials to populate grounded reading pointers.")
        with col_pq:
            with st.container(border=True):
                st.markdown("#### Recommended Practice & Due Review")
                if study_snap["due_daily5"]:
                    st.markdown("**Due Daily 5 Review Items:**")
                    for d5 in study_snap["due_daily5"]:
                        st.caption(f"• [{d5['subject']} · {d5['topic']}] {d5['question_text'][:95]}")
                if study_snap["practice_quizzes"]:
                    for pq in study_snap["practice_quizzes"]:
                        pc1, pc2 = st.columns([1.8, 0.9], vertical_alignment="center")
                        with pc1:
                            st.markdown(f"**{pq['quiz_code']}** · {pq['subject']} ({pq['topic']})")
                        with pc2:
                            st.button(
                                "Practice",
                                key=f"study_prac_{pq['quiz_id']}",
                                width="stretch",
                                on_click=_open_quiz_instructions,
                                args=(int(pq["quiz_id"]),),
                            )
                elif not study_snap["due_daily5"]:
                    st.caption("No matching approved quizzes queued.")

    st.download_button(
        "Download Personal Study Report (.md)",
        data=build_student_study_report_markdown(study_snap),
        file_name=f"study_report_{_slugify(student_name)}.md",
        mime="text/markdown",
        type="primary",
        key="student_study_report_dl_btn",
    )


def render() -> None:
    """Render the independent Student Portal and clean Student sidebar."""
    current_student = st.session_state.get("current_student")
    if current_student not in STUDENT_PROFILES:
        current_student = STUDENT_PROFILES[0]
        st.session_state["current_student"] = current_student

    valid_ws = {label for label, _ in STUDENT_NAV_ITEMS}
    active_ws = st.session_state.get("active_workspace")
    if active_ws not in valid_ws:
        active_ws = "Home"
        st.session_state["active_workspace"] = active_ws
    st.session_state["workspace"] = active_ws

    _render_student_sidebar(active_ws, current_student)

    routes = {
        "Home": lambda: _render_home(current_student),
        "Discover Quizzes": lambda: _render_discover(current_student),
        "Adaptive Practice": lambda: adaptive_arena.render_adaptive_practice(
            current_student,
            on_open_daily5=lambda: _nav_student("Daily 5"),
            on_open_discover=lambda: _nav_student("Discover Quizzes"),
        ),
        "Daily 5": lambda: adaptive_arena.render_daily5(
            current_student,
            on_open_adaptive=lambda: _nav_student("Adaptive Practice"),
        ),
        "My Assessments": lambda: _render_my_assessments(current_student),
        "My Results": lambda: _render_my_results(current_student),
        "Attempt History": lambda: _render_attempt_history(current_student),
        "My Progress": lambda: _render_progress(current_student),
    }
    routes[active_ws]()
