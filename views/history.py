"""Workspace 3 — History & Review Analytics (scheduled for next implementation task)."""

from __future__ import annotations

import streamlit as st

from styles import render_alert, render_hero, render_status_pill


def render() -> None:
    """Render placeholder view until Workspace 3 analytics is implemented."""
    st.markdown(
        render_hero(
            title="History & Review Analytics",
            subtitle="Attempt KPI dashboard, historical reviews, Incorrect Only filter, and Markdown report export.",
            eyebrow="WORKSPACE 03 · HISTORY & REVIEW",
            pills_html=render_status_pill("NEXT TASK", kind="info"),
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_alert(
            "info",
            "History & Review Ready for Workspace 3 Task",
            "Use the Generate workspace or wait for the next task to inspect full attempt analytics.",
        ),
        unsafe_allow_html=True,
    )
