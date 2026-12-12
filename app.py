"""Main role-gated entrypoint for QuizForge AI (Faculty Portal & Student Portal)."""

from __future__ import annotations

import sqlite3
from typing import Any

import streamlit as st

import config
import db
from styles import inject_css, render_alert
from views import faculty_portal, role_gate, student_portal


def _init_session_state() -> None:
    """Initialize dual-portal session-state architecture once per session."""
    defaults: dict[str, Any] = {
        "active_role": None,  # None | "faculty" | "student"
        "active_workspace": "Overview",
        "workspace": "Overview",
        "active_quiz_id": None,
        "active_attempt_id": None,
        "current_student": "Aarav Sharma",
        "student_answers": {},
        "student_stage": "join",
        "student_active_quiz_id": None,
        "student_selected_attempt_id": None,
        "student_join_found_id": None,
        "student_join_error": None,
        "faculty_preview_mode": False,
        "user_engine_pref": None,
        "studio_preset_pills": None,
        "studio_result": None,
        "studio_quiz_id": None,
        "studio_error": None,
        "llm_connection_result": None,
        "llm_cfg_fingerprint": None,
        "_prev_arena_view_mode": "Focus Mode",
        "arena_q_index": 0,
        "arena_submitted_attempt_id": None,
        "arena_confirm_unanswered": False,
        "arena_submission_token": None,
        "arena_completed_tokens": set(),
        "history_attempt_id": None,
        "course_brain_tab": "Course Materials",
        "_prev_course_brain_tab": "Course Materials",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def main() -> None:
    """Application entrypoint routing cleanly across Role Gate, Faculty Portal, and Student Portal."""
    initial_role = st.session_state.get("active_role")
    st.set_page_config(
        page_title="QuizForge AI",
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="collapsed" if initial_role is None else "expanded",
    )
    inject_css()
    _init_session_state()

    try:
        db.init_course_brain_db()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert(
                "error",
                "Database Initialization Failed",
                config.redact_secret(str(exc)),
            ),
            unsafe_allow_html=True,
        )
        return

    pending_toast = st.session_state.pop("_pending_seed_toast", None)
    if pending_toast:
        st.toast(pending_toast, icon="✅")

    pending_seed_err = st.session_state.pop("_pending_seed_error", None)
    if pending_seed_err:
        st.markdown(
            render_alert("error", "Sample Seeding Error", str(pending_seed_err)),
            unsafe_allow_html=True,
        )

    role = st.session_state.get("active_role")
    try:
        if role == "faculty":
            faculty_portal.render()
        elif role == "student":
            student_portal.render()
        else:
            st.session_state["active_role"] = None
            role_gate.render()
    except (sqlite3.Error, ValueError) as exc:
        st.markdown(
            render_alert(
                "error",
                "Workspace Operation Failed",
                config.redact_secret(str(exc)),
            ),
            unsafe_allow_html=True,
        )
    except Exception as exc:  # pragma: no cover - defensive top-level guard
        st.markdown(
            render_alert(
                "error",
                "Unexpected Application Error",
                config.redact_secret(str(exc)),
            ),
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    main()
