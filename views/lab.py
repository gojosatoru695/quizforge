"""Workspace 4 — Database & Validation Lab (scheduled for next implementation task)."""

from __future__ import annotations

import streamlit as st

from styles import render_alert, render_hero, render_status_pill


def render() -> None:
    """Render placeholder view until Workspace 4 DB Lab is implemented."""
    st.markdown(
        render_hero(
            title="Database & Validation Lab",
            subtitle="Inspect all five normalized SQLite tables and verify live Pydantic v2 rejection of malformed payloads.",
            eyebrow="WORKSPACE 04 · DB & VALIDATION LAB",
            pills_html=render_status_pill("NEXT TASK", kind="info"),
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_alert(
            "info",
            "Database & Validation Lab Ready for Workspace 4 Task",
            "SQLite tables and schema inspection are live in `db.py`.",
        ),
        unsafe_allow_html=True,
    )
