"""Independent Faculty Portal shell and 7-destination sidebar router."""

from __future__ import annotations

import html
import sqlite3

import streamlit as st

import config
import llm_service
from seed_db import seed_database
from styles import (
    render_alert,
    render_sidebar_brand,
    render_sidebar_profile_card,
    render_status_pill,
)
from views import course_brain, faculty_builder, faculty_catalog, history, lab, radar

FACULTY_NAV_ITEMS: tuple[tuple[str, str], ...] = (
    ("Overview", "f_nav_overview"),
    ("Create Quiz", "f_nav_create"),
    ("Course Brain", "f_nav_brain"),
    ("Question Bank", "f_nav_bank"),
    ("My Quizzes", "f_nav_quizzes"),
    ("Assignments & Sessions", "f_nav_assignments"),
    ("Results & Analytics", "f_nav_analytics"),
    ("Misconception Radar", "f_nav_radar"),
    ("Database & Validation Lab", "f_nav_lab"),
)


def _nav_faculty(target: str) -> None:
    st.session_state["active_workspace"] = target
    st.session_state["workspace"] = target


def _switch_to_portal_gate() -> None:
    st.session_state["active_role"] = None
    st.session_state["faculty_preview_mode"] = False


def _sync_engine_selector() -> None:
    chosen = st.session_state.get("sidebar_engine_mode")
    if chosen in ("Live LLM", "Mock Mode"):
        st.session_state["user_engine_pref"] = chosen
        st.session_state["use_mock_mode"] = chosen == "Mock Mode"
        st.session_state["studio_error"] = None


def _choose_mock_mode() -> None:
    st.session_state["user_engine_pref"] = "Mock Mode"
    st.session_state["use_mock_mode"] = True
    st.session_state["sidebar_engine_mode"] = "Mock Mode"
    st.session_state["studio_error"] = None


def _run_connection_test() -> None:
    st.session_state["llm_connection_result"] = llm_service.test_llm_connection()
    st.session_state["llm_cfg_fingerprint"] = config.get_llm_config_fingerprint()


def _reload_dotenv_config() -> None:
    config.load_project_env(override=True)
    st.session_state["llm_connection_result"] = None
    st.session_state["llm_cfg_fingerprint"] = config.get_llm_config_fingerprint()
    st.session_state["studio_error"] = None


def _seed_sample_data() -> None:
    try:
        counts = seed_database(reset=False)
        st.session_state["_pending_seed_toast"] = (
            f"Database ready: {counts['quizzes']} quizzes, "
            f"{counts['questions']} questions, {counts['attempts']} attempts."
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        st.session_state["_pending_seed_error"] = config.redact_secret(str(exc))


def _resolve_engine_state(config_valid: bool) -> str:
    if not config_valid:
        st.session_state["use_mock_mode"] = True
        st.session_state["sidebar_engine_mode"] = "Mock Mode"
        return "Mock Mode"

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
    cfg = config.get_llm_config()
    cfg_errors = config.validate_llm_config(cfg)
    config_valid = len(cfg_errors) == 0

    current_fp = config.get_llm_config_fingerprint()
    if st.session_state.get("llm_cfg_fingerprint") != current_fp:
        st.session_state["llm_cfg_fingerprint"] = current_fp
        st.session_state["llm_connection_result"] = None

    effective_mode = _resolve_engine_state(config_valid)
    conn_res: llm_service.ConnectionTestResult | None = st.session_state.get("llm_connection_result")

    provider_safe = html.escape(str(cfg["provider_name"]))
    model_safe = html.escape(config.redact_secret(str(cfg["model"])))

    if not config_valid:
        pill = render_status_pill("MOCK MODE", kind="mock")
        summary_html = f"<strong>Live LLM not configured.</strong><br/>{html.escape(cfg_errors[0])}"
    elif conn_res is not None and conn_res.ok:
        pill = render_status_pill("LIVE LLM CONNECTED", kind="valid")
        summary_html = (
            f"Verified: <strong>{provider_safe}</strong> ({conn_res.latency_ms:.0f} ms)<br/>"
            f"Model: <code>{model_safe}</code>"
        )
    elif conn_res is not None and not conn_res.ok:
        pill = render_status_pill("CONNECTION FAILED", kind="error")
        summary_html = f"<strong>{provider_safe} check failed:</strong> {html.escape(conn_res.message)}"
    else:
        pill = render_status_pill("LIVE LLM CONFIGURED", kind="live")
        summary_html = (
            f"Provider: <strong>{provider_safe}</strong><br/>Model: <code>{model_safe}</code>"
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
    )

    if config_valid:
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
                    f"{conn_res.message} {conn_res.troubleshooting}",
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
                "Copy `.env.example` to `.env`, set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`, then restart Streamlit or click Reload `.env`."
            )
            st.button(
                "Reload .env",
                key="reload_dotenv_btn",
                width="stretch",
                on_click=_reload_dotenv_config,
            )


def _render_faculty_sidebar(active_ws: str) -> None:
    """Render Faculty Portal navigation at top and profile + Switch Portal at bottom."""
    with st.sidebar:
        st.markdown(
            render_sidebar_brand("Faculty Assessment Portal"),
            unsafe_allow_html=True,
        )
        st.markdown('<div class="oa-nav-label">Faculty Portal</div>', unsafe_allow_html=True)
        with st.container(key="sidebar_nav_group"):
            for label, widget_key in FACULTY_NAV_ITEMS:
                st.button(
                    label,
                    key=widget_key,
                    type="primary" if active_ws == label else "secondary",
                    width="stretch",
                    on_click=_nav_faculty,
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

        st.markdown(
            render_sidebar_profile_card(
                "Dr. Ananya Rao",
                "FACULTY PROFILE (DEMO)",
                "Simulated instructor · Full studio & lab access",
            ),
            unsafe_allow_html=True,
        )
        st.button(
            "Switch Portal",
            key="faculty_switch_portal_btn",
            width="stretch",
            on_click=_switch_to_portal_gate,
        )


def render() -> None:
    """Render the independent Faculty Portal and route across all 7 workspaces."""
    valid_ws = {label for label, _ in FACULTY_NAV_ITEMS}
    active_ws = st.session_state.get("active_workspace")
    if active_ws not in valid_ws:
        active_ws = "Overview"
        st.session_state["active_workspace"] = active_ws
    st.session_state["workspace"] = active_ws

    _render_faculty_sidebar(active_ws)

    routes = {
        "Overview": faculty_catalog.render_overview,
        "Create Quiz": faculty_builder.render,
        "Course Brain": course_brain.render,
        "Question Bank": faculty_catalog.render_question_bank,
        "My Quizzes": faculty_catalog.render_my_quizzes,
        "Assignments & Sessions": faculty_catalog.render_assignments,
        "Results & Analytics": history.render,
        "Misconception Radar": radar.render,
        "Database & Validation Lab": lab.render,
    }
    routes[active_ws]()
