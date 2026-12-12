"""Entry Role Selection Gate for QuizForge AI (Faculty Portal vs Student Portal)."""

from __future__ import annotations

import streamlit as st

from styles import render_portal_card, render_portal_welcome


def _enter_faculty() -> None:
    """Switch application into the Faculty Portal starting at Overview."""
    st.session_state["active_role"] = "faculty"
    st.session_state["active_workspace"] = "Overview"
    st.session_state["workspace"] = "Overview"
    st.session_state["faculty_preview_mode"] = False


def _enter_student() -> None:
    """Switch application into the Student Portal starting at Home."""
    st.session_state["active_role"] = "student"
    st.session_state["active_workspace"] = "Home"
    st.session_state["workspace"] = "Home"
    st.session_state["faculty_preview_mode"] = False


def render() -> None:
    """Render the welcome portal gate without pretending to be real authentication."""
    st.markdown(render_portal_welcome(), unsafe_allow_html=True)

    col_fac, col_stu = st.columns(2, gap="large")
    with col_fac:
        st.markdown(
            render_portal_card(
                role_kind="faculty",
                eyebrow="FACULTY PORTAL",
                title="Faculty Portal",
                description="Create assessments, manage question banks and evaluate student performance.",
                bullets=(
                    "AI Quiz Generator & Manual MCQ Builder with live editing",
                    "Curated Question Bank, My Quizzes & deterministic join codes",
                    "Results Analytics, Student Inspection & SQLite Validation Lab",
                ),
            ),
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        st.button(
            "Enter Faculty Workspace",
            key="enter_faculty_btn",
            type="primary",
            width="stretch",
            on_click=_enter_faculty,
        )

    with col_stu:
        st.markdown(
            render_portal_card(
                role_kind="student",
                eyebrow="STUDENT PORTAL",
                title="Student Portal",
                description="Discover assessments, take quizzes and track your academic progress.",
                bullets=(
                    "Browse published quizzes or join directly using a quiz code",
                    "Distraction-free Focus Mode & full Exam Sheet switching",
                    "Instant scoring, answer rationales, history & mastery tracking",
                ),
            ),
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        st.button(
            "Enter Student Workspace",
            key="enter_student_btn",
            type="primary",
            width="stretch",
            on_click=_enter_student,
        )

    st.caption(
        "Simulated academic roles share a single persistent SQLite catalog (`quiz_app.db`). "
        "Switch portals anytime using Switch Portal in the sidebar."
    )
