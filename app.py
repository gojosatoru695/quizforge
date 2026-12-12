"""Thin Streamlit entrypoint for QuizForge AI (Obsidian Academic UI)."""

from __future__ import annotations

import html
import sqlite3
from typing import Any

import streamlit as st

import config
import db
import llm_service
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
    defaults: dict[str, Any] = {
        "workspace": "Generate",
        "_prev_workspace": "Generate",
        "subject": "Python Basics",
        "topic": "Functions, Scope & Lists",
        "difficulty": "Easy",
        "_prev_difficulty": "Easy",
        "num_questions": 5,
        "user_engine_pref": None,
        "studio_preset_pills": None,
        "studio_result": None,
        "studio_quiz_id": None,
        "studio_error": None,
        "llm_connection_result": None,
        "llm_cfg_fingerprint": None,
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


def _navigate_workspace(target: str) -> None:
    """Switch active workspace cleanly via sidebar navigation callback."""
    st.session_state["workspace"] = target
    st.session_state["_prev_workspace"] = target


def _sync_engine_selector() -> None:
    """Persist explicit user engine preference across Streamlit reruns."""
    chosen = st.session_state.get("sidebar_engine_mode")
    if chosen in ("Live LLM", "Mock Mode"):
        st.session_state["user_engine_pref"] = chosen
        st.session_state["use_mock_mode"] = chosen == "Mock Mode"
        st.session_state["studio_error"] = None


def _choose_mock_mode() -> None:
    """Explicitly switch inference engine preference to Mock Mode."""
    st.session_state["user_engine_pref"] = "Mock Mode"
    st.session_state["use_mock_mode"] = True
    st.session_state["sidebar_engine_mode"] = "Mock Mode"
    st.session_state["studio_error"] = None


def _run_connection_test() -> None:
    """Execute explicit lightweight provider connection probe only when requested."""
    st.session_state["llm_connection_result"] = llm_service.test_llm_connection()
    st.session_state["llm_cfg_fingerprint"] = config.get_llm_config_fingerprint()


def _reload_dotenv_config() -> None:
    """Reload `.env` from project root on explicit user click and clear cached probe."""
    config.load_project_env(override=True)
    st.session_state["llm_connection_result"] = None
    st.session_state["llm_cfg_fingerprint"] = config.get_llm_config_fingerprint()
    st.session_state["studio_error"] = None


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


def _resolve_engine_state(config_valid: bool) -> str:
    """Compute effective engine mode without permanently locking Mock Mode."""
    if not config_valid:
        st.session_state["use_mock_mode"] = True
        st.session_state["sidebar_engine_mode"] = "Mock Mode"
        return "Mock Mode"

    # Honor explicit caller overrides (e.g. AppTest setting use_mock_mode=False) when no selector pick was saved.
    pref = st.session_state.get("user_engine_pref")
    if pref in ("Live LLM", "Mock Mode"):
        desired = pref
    elif st.session_state.get("use_mock_mode") is True:
        desired = "Mock Mode"
    else:
        desired = "Live LLM"

    st.session_state["use_mock_mode"] = desired == "Mock Mode"
    st.session_state["sidebar_engine_mode"] = desired
    return desired


def _render_inference_engine_sidebar() -> None:
    """Render sidebar Inference Engine diagnostics, connection test, and selector."""
    cfg = config.get_llm_config()
    cfg_errors = config.validate_llm_config(cfg)
    config_valid = len(cfg_errors) == 0

    current_fp = config.get_llm_config_fingerprint()
    if st.session_state.get("llm_cfg_fingerprint") != current_fp:
        st.session_state["llm_cfg_fingerprint"] = current_fp
        st.session_state["llm_connection_result"] = None

    effective_mode = _resolve_engine_state(config_valid)
    conn_res: llm_service.ConnectionTestResult | None = st.session_state.get(
        "llm_connection_result"
    )

    provider_safe = html.escape(str(cfg["provider_name"]))
    base_url_safe = html.escape(str(cfg["base_url"]))
    model_safe = html.escape(config.redact_secret(str(cfg["model"])))

    if not config_valid:
        pill = render_status_pill("MOCK MODE", kind="mock")
        summary_html = (
            f"<strong>Live LLM not configured.</strong><br/>{html.escape(cfg_errors[0])}"
        )
    elif conn_res is not None and conn_res.ok:
        pill = render_status_pill("LIVE LLM CONNECTED", kind="valid")
        summary_html = (
            f"Verified: <strong>{provider_safe}</strong> ({conn_res.latency_ms:.0f} ms)<br/>"
            f"Model: <code>{model_safe}</code>"
        )
    elif conn_res is not None and not conn_res.ok:
        pill = render_status_pill("CONNECTION FAILED", kind="error")
        summary_html = (
            f"<strong>{provider_safe} check failed:</strong> {html.escape(conn_res.message)}"
        )
    else:
        pill = render_status_pill("LIVE LLM CONFIGURED", kind="live")
        summary_html = (
            f"Provider: <strong>{provider_safe}</strong><br/>"
            f"Endpoint: <code>{base_url_safe}</code><br/>"
            f"Model: <code>{model_safe}</code>"
        )

    st.markdown(
        f'<div class="oa-nav-label">Inference Engine</div>{pill}'
        f'<p class="oa-engine-note">{summary_html}</p>',
        unsafe_allow_html=True,
    )

    st.radio(
        "Engine Mode",
        options=["Live LLM", "Mock Mode"],
        key="sidebar_engine_mode",
        disabled=not config_valid,
        on_change=_sync_engine_selector,
        help=(
            "Choose Live LLM (requires valid `.env` credentials) or Demo-Safe Mock Mode."
            if config_valid
            else "Live LLM is disabled until valid credentials and model settings exist in `.env`."
        ),
    )

    if config_valid:
        if effective_mode == "Mock Mode":
            st.caption("Mock Mode selected — click Live LLM above to use your configured endpoint.")
        st.button(
            "Test Connection",
            key="test_connection_btn",
            type="secondary",
            width="stretch",
            on_click=_run_connection_test,
        )
        if conn_res is not None and not conn_res.ok:
            st.markdown(
                render_alert(
                    "error",
                    "Provider Check Failed",
                    f"{conn_res.message} Troubleshooting: {conn_res.troubleshooting}",
                ),
                unsafe_allow_html=True,
            )
            if effective_mode != "Mock Mode":
                st.button(
                    "Continue using Mock Mode",
                    key="continue_mock_after_test_fail_btn",
                    width="stretch",
                    on_click=_choose_mock_mode,
                )
    else:
        with st.expander("Setup Live LLM (.env)", expanded=False):
            st.caption(
                "1. Copy `.env.example` to `.env` in the project root.\n"
                "2. Set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`.\n"
                "3. Restart Streamlit (or click Reload `.env` below)."
            )
            st.caption(
                "Providers & API Keys:\n"
                "• OpenAI (`platform.openai.com`)\n"
                "• Google Gemini (`aistudio.google.com`)\n"
                "• Groq (`console.groq.com`)\n"
                "• OpenRouter (`openrouter.ai`)\n"
                "• NVIDIA NIM (`build.nvidia.com`)"
            )
            st.button(
                "Reload .env",
                key="reload_dotenv_btn",
                width="stretch",
                on_click=_reload_dotenv_config,
            )


def _render_sidebar() -> None:
    """Render quiet left sidebar navigation, Inference Engine diagnostics, and demo controls."""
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
        _render_inference_engine_sidebar()

        with st.expander("Demo & engine controls", expanded=False):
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
