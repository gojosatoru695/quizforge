"""Thin Streamlit entrypoint for QuizForge AI (Obsidian Academic UI)."""

from __future__ import annotations

import sqlite3
from typing import Any

import streamlit as st

import config
import db
from seed_db import seed_database
from styles import (
    inject_css,
    render_alert,
    render_sidebar_brand,
    render_sidebar_counters,
    render_status_pill,
)
from views import arena, history, lab, studio

WORKSPACES: tuple[str, ...] = (
    "Generate",
    "Student Arena",
    "History & Review",
    "Database & Validation Lab",
)

SIDEBAR_PRESETS: tuple[tuple[str, str, str], ...] = (
    ("Python Basics", "Functions, Scope & Lists", "preset_python"),
    ("SQL Fundamentals", "Joins, GROUP BY & ACID", "preset_sql"),
    ("Data Structures", "Trees, Heaps & Hash Tables", "preset_dsa"),
    ("Operating Systems", "Processes, Deadlocks & Virtual Memory", "preset_os"),
    ("LLM Fundamentals", "Attention, RAG & Structured Output", "preset_llm"),
)


def _init_session_state() -> None:
    """Initialize required session-state defaults once per session."""
    defaults: dict[str, Any] = {
        "workspace": "Generate",
        "_prev_workspace": "Generate",
        "subject": "Python Basics",
        "topic": "Functions, Scope & Lists",
        "difficulty": "Easy",
        "_prev_difficulty": "Easy",
        "num_questions": 5,
        "use_mock_mode": not config.has_live_llm(),
        "studio_result": None,
        "studio_quiz_id": None,
        "studio_error": None,
        "active_quiz_id": None,
        "arena_loaded_quiz_id": None,
        "answers": {},
        "arena_student_name": "Aarav Sharma",
        "arena_view_mode": "Focus Mode",
        "_prev_arena_view_mode": "Focus Mode",
        "arena_q_index": 0,
        "arena_submitted_attempt_id": None,
        "arena_confirm_unanswered": False,
        "arena_submission_token": None,
        "arena_completed_tokens": set(),
        "history_attempt_id": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _apply_preset(subject: str, topic: str) -> None:
    """Populate Studio subject/topic inputs via callback and navigate to Generate."""
    st.session_state["subject"] = subject
    st.session_state["topic"] = topic
    st.session_state["studio_error"] = None
    st.session_state["workspace"] = "Generate"
    st.session_state["_prev_workspace"] = "Generate"


def _seed_sample_data() -> None:
    """Run idempotent sample DB seeder and queue a toast notification."""
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Database ready: {counts['quizzes']} quizzes, "
            f"{counts['questions']} questions, {counts['attempts']} attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = config.redact_secret(str(exc))


def _keep_valid_workspace() -> None:
    """Treat segmented_control None deselection as keeping the previous workspace."""
    if st.session_state.get("workspace") is None:
        st.session_state["workspace"] = st.session_state.get("_prev_workspace", "Generate")
    else:
        st.session_state["_prev_workspace"] = st.session_state["workspace"]


def _render_sidebar() -> None:
    """Render the Control Center sidebar."""
    with st.sidebar:
        st.markdown(render_sidebar_brand(), unsafe_allow_html=True)

        has_key = config.has_live_llm()
        with st.container(border=True):
            st.markdown("**Inference Engine**")
            if has_key:
                use_mock = st.toggle(
                    "Mock Mode (Demo-Safe)",
                    key="use_mock_mode",
                    help="Switch between Live OpenAI-compatible LLM and offline Mock Mode.",
                )
                if use_mock:
                    st.markdown(render_status_pill("MOCK MODE", kind="mock"), unsafe_allow_html=True)
                    st.markdown(
                        render_alert(
                            "warn",
                            "Demo-Safe Override",
                            "Running offline curated & template mock MCQs. Turn off Mock Mode to call Live LLM.",
                        ),
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(render_status_pill("LIVE LLM", kind="live"), unsafe_allow_html=True)
                    st.markdown(
                        render_alert(
                            "live",
                            "Live Endpoint Active",
                            f"Using model `{config.get_llm_model()}` via configured `.env` provider.",
                        ),
                        unsafe_allow_html=True,
                    )
            else:
                st.toggle(
                    "Mock Mode (Demo-Safe)",
                    value=True,
                    disabled=True,
                    key="use_mock_mode_locked",
                    help="Set a valid LLM_API_KEY in .env to unlock Live LLM mode.",
                )
                st.markdown(render_status_pill("MOCK MODE", kind="mock"), unsafe_allow_html=True)
                st.markdown(
                    render_alert(
                        "warn",
                        "No API Key Detected",
                        "Running offline Mock Mode. To enable Live LLM, copy `.env.example` to `.env` and set `LLM_API_KEY`.",
                    ),
                    unsafe_allow_html=True,
                )

        st.markdown("**Quick-Fill Presets**")
        for subj, topic, key in SIDEBAR_PRESETS:
            st.button(
                subj,
                key=key,
                width="stretch",
                on_click=_apply_preset,
                args=(subj, topic),
            )

        st.divider()
        try:
            counts = db.table_counts()
            st.markdown("**Live Database Counters**")
            st.markdown(
                render_sidebar_counters(
                    counts["quizzes"],
                    counts["questions"],
                    counts["attempts"],
                ),
                unsafe_allow_html=True,
            )
        except sqlite3.Error as exc:
            st.markdown(
                render_alert("error", "DB Counter Error", str(exc)),
                unsafe_allow_html=True,
            )
        st.button(
            "Seed Sample Data",
            key="seed_btn",
            width="stretch",
            on_click=_seed_sample_data,
        )


def main() -> None:
    """Application entrypoint."""
    st.set_page_config(
        page_title="QuizForge AI",
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_css()
    _init_session_state()

    try:
        db.init_db()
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

    _render_sidebar()

    if st.session_state.get("workspace") is None:
        st.session_state["workspace"] = st.session_state.get("_prev_workspace", "Generate")

    selected_ws = st.segmented_control(
        "Workspace",
        options=WORKSPACES,
        key="workspace",
        on_change=_keep_valid_workspace,
        label_visibility="collapsed",
    )
    active_workspace = selected_ws or st.session_state.get("_prev_workspace", "Generate")
    st.session_state["_prev_workspace"] = active_workspace

    view_map = {
        "Generate": studio.render,
        "Student Arena": arena.render,
        "History & Review": history.render,
        "Database & Validation Lab": lab.render,
    }
    try:
        view_map[active_workspace]()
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
