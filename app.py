"""Thin Streamlit entrypoint for QuizForge AI (Obsidian Academic UI)."""

from __future__ import annotations

import html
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
    render_status_pill,
)
from views import arena, history, lab, studio

WORKSPACE_ITEMS: tuple[tuple[str, str], ...] = (
    ("Generate", "nav_generate"),
    ("Student Arena", "nav_arena"),
    ("History & Review", "nav_history"),
    ("Database & Validation Lab", "nav_lab"),
)


def _init_session_state() -> None:
    """Initialize required session-state defaults once per session."""
    has_key = config.has_live_llm()
    defaults: dict[str, Any] = {
        "workspace": "Generate",
        "_prev_workspace": "Generate",
        "subject": "Python Basics",
        "topic": "Functions, Scope & Lists",
        "difficulty": "Easy",
        "_prev_difficulty": "Easy",
        "num_questions": 5,
        "use_mock_mode": not has_key,
        "studio_preset_pills": None,
        "studio_result": None,
        "studio_quiz_id": None,
        "studio_error": None,
        "active_quiz_id": None,
        "arena_loaded_quiz_id": None,
        "arena_started_quiz_ids": set(),
        "answers": {},
        "_saved_student_name": "Aarav Sharma",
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

    if "sidebar_live_toggle" not in st.session_state:
        st.session_state["sidebar_live_toggle"] = has_key and not bool(
            st.session_state.get("use_mock_mode", False)
        )


def _navigate_workspace(target: str) -> None:
    """Switch active workspace cleanly via sidebar navigation callback."""
    st.session_state["workspace"] = target
    st.session_state["_prev_workspace"] = target


def _sync_live_toggle() -> None:
    """Keep internal Mock Mode flag synced with the sidebar Live LLM toggle."""
    live_enabled = bool(st.session_state.get("sidebar_live_toggle", False))
    st.session_state["use_mock_mode"] = not live_enabled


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


def _render_sidebar() -> None:
    """Render quiet left sidebar navigation, compact engine status, and demo controls."""
    active_ws = st.session_state.get("workspace") or st.session_state.get(
        "_prev_workspace", "Generate"
    )

    with st.sidebar:
        st.markdown(render_sidebar_brand(), unsafe_allow_html=True)

        st.markdown('<div class="oa-nav-label">Workspaces</div>', unsafe_allow_html=True)
        with st.container(key="sidebar_nav_group"):
            for label, widget_key in WORKSPACE_ITEMS:
                is_active = active_ws == label
                st.button(
                    label,
                    key=widget_key,
                    type="primary" if is_active else "secondary",
                    width="stretch",
                    on_click=_navigate_workspace,
                    args=(label,),
                )

        st.divider()

        has_key = config.has_live_llm()
        use_mock = True if not has_key else bool(st.session_state.get("use_mock_mode", False))
        if has_key and not use_mock:
            pill = render_status_pill("LIVE LLM", kind="live")
            note = f"Active: {html.escape(config.get_llm_model())} via configured `.env` endpoint."
        elif has_key:
            pill = render_status_pill("MOCK MODE", kind="mock")
            note = "Demo override active — Live LLM key configured in `.env`."
        else:
            pill = render_status_pill("MOCK MODE", kind="mock")
            note = "Live LLM disabled — no valid LLM_API_KEY configured."

        st.markdown(
            f'<div class="oa-nav-label">Engine</div>{pill}'
            f'<p class="oa-engine-note">{note}</p>',
            unsafe_allow_html=True,
        )

        with st.expander("Demo & engine controls", expanded=False):
            if has_key:
                st.toggle(
                    "Live LLM Mode",
                    key="sidebar_live_toggle",
                    on_change=_sync_live_toggle,
                    help="Turn off to run offline curated & template Mock Mode.",
                )
            else:
                st.toggle(
                    "Live LLM Mode",
                    value=False,
                    disabled=True,
                    key="sidebar_live_toggle_disabled",
                    help="Configure a non-placeholder LLM_API_KEY in .env to enable Live LLM.",
                )
                st.caption(
                    "To enable Live LLM: copy `.env.example` to `.env`, set `LLM_API_KEY`, and restart."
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

    active_workspace = st.session_state.get("workspace") or st.session_state.get(
        "_prev_workspace", "Generate"
    )
    if active_workspace not in dict(WORKSPACE_ITEMS):
        active_workspace = "Generate"
    st.session_state["workspace"] = active_workspace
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
