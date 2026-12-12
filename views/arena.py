"""Workspace 2 — Student Arena (scheduled for next implementation task)."""

from __future__ import annotations

import streamlit as st

from styles import render_alert, render_hero, render_status_pill


def render() -> None:
    """Render placeholder view until Workspace 2 runner is implemented."""
    st.markdown(
        render_hero(
            title="Student Assessment Arena",
            subtitle="Interactive Focus Mode and Exam Sheet Mode quiz runner with live progress and instant mastery grading.",
            eyebrow="WORKSPACE 02 · STUDENT ARENA",
            pills_html=render_status_pill("NEXT TASK", kind="info"),
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_alert(
            "info",
            "Student Arena Ready for Workspace 2 Task",
            f"Active quiz selected: Quiz #{st.session_state.get('active_quiz_id') or 'None'}.",
        ),
        unsafe_allow_html=True,
    )
