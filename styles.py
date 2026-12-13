"""Obsidian Academic design system: additive CSS and sanitized HTML helpers.

Base theme colors, sidebar palette, and Google Fonts (`Plus Jakarta Sans` and
`JetBrains Mono`) live in `.streamlit/config.toml`. This module injects concise
additive CSS using `data-testid` hooks verified in Streamlit 1.68.0's live DOM
and provides pure presentational, HTML-escaped UI helpers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import re
import textwrap
from typing import Any

import streamlit as st

_STATUS_KINDS: dict[str, dict[str, str]] = {
    "live": {
        "fg": "#A5B4FC",
        "solid": "#6366F1",
        "bg": "rgba(99, 102, 241, 0.14)",
        "border": "rgba(99, 102, 241, 0.45)",
    },
    "mock": {
        "fg": "#FBBF24",
        "solid": "#F59E0B",
        "bg": "rgba(245, 158, 11, 0.14)",
        "border": "rgba(245, 158, 11, 0.45)",
    },
    "valid": {
        "fg": "#34D399",
        "solid": "#10B981",
        "bg": "rgba(16, 185, 129, 0.14)",
        "border": "rgba(16, 185, 129, 0.45)",
    },
    "info": {
        "fg": "#CBD5E1",
        "solid": "#6366F1",
        "bg": "rgba(148, 163, 184, 0.12)",
        "border": "rgba(148, 163, 184, 0.30)",
    },
    "warn": {
        "fg": "#FBBF24",
        "solid": "#F59E0B",
        "bg": "rgba(245, 158, 11, 0.14)",
        "border": "rgba(245, 158, 11, 0.45)",
    },
    "error": {
        "fg": "#FB7185",
        "solid": "#F43F5E",
        "bg": "rgba(244, 63, 94, 0.14)",
        "border": "rgba(244, 63, 94, 0.45)",
    },
}

_ACCENT_TO_KIND = {
    "indigo": "live",
    "mint": "valid",
    "emerald": "valid",
    "amber": "warn",
    "rose": "error",
    "slate": "info",
}

# Verified against Streamlit 1.68.0 live DOM (stAppViewContainer, stMainBlockContainer,
# stMain, stSidebar, stLayoutWrapper, stVerticalBlock, stBaseButton-*, stButtonGroup,
# stRadioGroup, stRadioOption, stTextInputField, stDataFrame).
_ADDITIVE_CSS = """
<style>
:root {
  --bg: #0B0F19;
  --surface: #111827;
  --border: rgba(255, 255, 255, .10);
  --indigo: #6366F1;
  --mint: #10B981;
  --amber: #F59E0B;
  --rose: #F43F5E;
  --muted: #A5B4C8;
}
[data-testid="stAppViewContainer"] {
  background: radial-gradient(ellipse 80% 42% at 50% -6%, rgba(99, 102, 241, 0.13), transparent 62%), var(--bg);
}
[data-testid="stMainBlockContainer"] { max-width: none; width: 100%; padding: 1.25rem 2.25rem 2.75rem; }
@media (max-width: 1100px) { [data-testid="stMainBlockContainer"] { padding: 1rem 1.25rem 2.25rem; } }
[data-testid="stSidebar"] { border-right: 1px solid var(--border); }
[data-testid="stDataFrame"] { max-width: 100%; overflow: hidden; }
[data-testid="stLayoutWrapper"]:has(> [data-testid="stVerticalBlock"][data-test-wrap="false"]) > [data-testid="stVerticalBlock"] {
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; min-width: 0;
}
[data-testid="stMain"] [data-testid="stBaseButton-primary"],
[data-testid="stMain"] [data-testid="stBaseButton-secondary"],
[data-testid="stDownloadButton"] button {
  white-space: normal !important; height: auto !important; min-height: 2.5rem !important; line-height: 1.25 !important; padding: 0.45rem 0.85rem !important;
}
[data-testid="stMain"] [data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg, var(--indigo) 0%, #4F46E5 100%) !important; color: #FFFFFF !important;
  border: 1px solid rgba(255, 255, 255, .16) !important; box-shadow: 0 4px 16px rgba(99, 102, 241, .28);
  transition: transform .15s ease, box-shadow .15s ease, filter .15s ease;
}
[data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover { transform: translateY(-1px); box-shadow: 0 8px 22px rgba(99, 102, 241, .40); filter: brightness(1.06); }
[data-testid="stMain"] [data-testid="stBaseButton-secondary"] {
  background: #161E31 !important; color: #E5E7EB !important; border: 1px solid rgba(255, 255, 255, .16) !important;
  transition: border-color .15s ease, background .15s ease;
}
[data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover { border-color: var(--indigo) !important; background: #1C263E !important; }
[class*="st-key-sidebar_nav_group"] button { justify-content: flex-start !important; text-align: left !important; padding: 8px 12px !important; border-radius: 10px !important; }
[class*="st-key-sidebar_nav_group"] [data-testid="stBaseButton-primary"] {
  background: rgba(99, 102, 241, .18) !important; color: #F8FAFC !important; border: 1px solid rgba(99, 102, 241, .60) !important;
  box-shadow: inset 3px 0 0 var(--indigo) !important; font-weight: 600 !important;
}
[class*="st-key-sidebar_nav_group"] [data-testid="stBaseButton-secondary"] {
  background: transparent !important; color: #CBD5E1 !important; border: 1px solid transparent !important;
}
[class*="st-key-sidebar_nav_group"] [data-testid="stBaseButton-secondary"]:hover { background: rgba(255, 255, 255, .05) !important; color: #F8FAFC !important; border-color: var(--border) !important; }
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][data-selected="true"] {
  background: rgba(99, 102, 241, .24) !important; border-color: var(--indigo) !important; color: #FFFFFF !important;
}
[class*="st-key-quiz_choice_"] [data-testid="stRadioGroup"] { display: flex; flex-direction: column; gap: 10px; width: 100%; }
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"] {
  width: 100%; background: #0E1525; border: 1px solid var(--border); border-radius: 12px; padding: 14px 18px;
  transition: border-color .15s ease, background .15s ease;
}
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"]:hover { background: #161F36; border-color: rgba(99, 102, 241, .65); }
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"]:has(input:checked) {
  background: rgba(99, 102, 241, .18); border-color: var(--indigo); box-shadow: 0 0 0 1px rgba(99, 102, 241, .50);
}
[data-testid="stBaseButton-primary"]:focus-visible, [data-testid="stBaseButton-secondary"]:focus-visible,
[data-testid="stButtonGroup"] button:focus-visible, [data-testid="stTextInputField"]:focus-visible,
[data-testid="stRadioOption"]:has(input:focus-visible) {
  outline: 2px solid var(--indigo) !important; outline-offset: 2px !important;
}
.oa-mono, .oa-pill, .oa-eyebrow, .oa-kpi-label, .oa-q-num, .oa-keycap, .oa-progress-head, .oa-inline-code, .oa-opt-tag {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
}
.oa-inline-code { background: rgba(99, 102, 241, .16); color: #C7D2FE; padding: 1px 6px; border-radius: 5px; font-size: .88em; }
.oa-sidebar-brand { padding: 4px 2px 12px 2px; border-bottom: 1px solid var(--border); margin-bottom: 12px; }
.oa-sidebar-title { font-size: 1.15rem; font-weight: 800; color: #F8FAFC; letter-spacing: -.02em; line-height: 1.2; }
.oa-sidebar-sub { font-size: .80rem; color: var(--muted); margin-top: 3px; line-height: 1.35; }
.oa-nav-label { font-size: .78rem; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: 4px 0 8px 2px; }
.oa-header { padding: 0 0 14px 0; margin-bottom: 16px; border-bottom: 1px solid var(--border); }
.oa-header-top { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.oa-eyebrow { font-size: .78rem; font-weight: 600; letter-spacing: .09em; text-transform: uppercase; color: #A5B4FC; margin-bottom: 4px; }
.oa-page-title { font-size: 1.55rem; font-weight: 800; letter-spacing: -.025em; color: #F8FAFC; margin: 0 0 4px 0; line-height: 1.2; }
.oa-page-sub { font-size: .94rem; color: var(--muted); margin: 0; max-width: 780px; line-height: 1.45; }
.oa-pill-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.oa-pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px; font-size: .78rem; font-weight: 600; white-space: nowrap; }
.oa-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 12px; }
.oa-kpi-grid.cols-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.oa-kpi-grid.cols-5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }
@media (max-width: 1180px) {
  .oa-kpi-grid.cols-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .oa-kpi-grid.cols-5 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 680px) { .oa-kpi-grid.cols-4, .oa-kpi-grid.cols-5 { grid-template-columns: minmax(0, 1fr); } }
.oa-results-grid { display: grid; grid-template-columns: minmax(230px, 270px) minmax(0, 1fr); gap: 14px; align-items: stretch; margin-bottom: 12px; }
.oa-results-kpis { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
@media (max-width: 960px) { .oa-results-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 560px) { .oa-results-kpis { grid-template-columns: minmax(0, 1fr); } }
.oa-kpi-card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 15px 17px; min-width: 0; transition: border-color .15s ease; }
.oa-kpi-card:hover { border-color: var(--indigo); }
.oa-kpi-label { font-size: .78rem; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin-bottom: 6px; line-height: 1.3; }
.oa-kpi-value { font-size: 1.48rem; font-weight: 800; color: #F8FAFC; letter-spacing: -.02em; line-height: 1.15; overflow-wrap: anywhere; }
.oa-kpi-hint { font-size: .82rem; color: var(--muted); margin-top: 5px; overflow-wrap: anywhere; line-height: 1.35; }
.oa-card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; margin-bottom: 14px; transition: border-color .15s ease; }
.oa-card:hover { border-color: rgba(99, 102, 241, .55); }
.oa-q-header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
.oa-q-num { font-size: .78rem; font-weight: 700; color: #A5B4FC; background: rgba(99, 102, 241, .14); border: 1px solid rgba(99, 102, 241, .35); border-radius: 8px; padding: 4px 10px; }
.oa-q-text { font-size: 1.02rem; font-weight: 600; color: #F8FAFC; line-height: 1.55; margin-bottom: 10px; }
.oa-opt-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 10px; }
.oa-opt-item { display: flex; align-items: flex-start; gap: 12px; background: #0E1525; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; font-size: .92rem; color: #E5E7EB; line-height: 1.45; }
.oa-opt-body { flex: 1; min-width: 0; }
.oa-opt-tag { display: inline-block; margin-left: 8px; font-size: .75rem; font-weight: 700; padding: 1px 7px; border-radius: 6px; vertical-align: middle; }
.oa-opt-item.is-correct { background: rgba(16, 185, 129, .14); border-color: rgba(16, 185, 129, .60); color: #ECFDF5; }
.oa-opt-item.is-correct .oa-opt-tag { background: rgba(16, 185, 129, .24); color: #6EE7B7; }
.oa-opt-item.is-wrong { background: rgba(244, 63, 94, .14); border-color: rgba(244, 63, 94, .60); color: #FFF1F2; }
.oa-opt-item.is-wrong .oa-opt-tag { background: rgba(244, 63, 94, .24); color: #FDA4AF; }
.oa-keycap { font-size: .78rem; font-weight: 700; width: 26px; min-width: 26px; height: 26px; display: inline-flex; align-items: center; justify-content: center; border-radius: 7px; background: rgba(99, 102, 241, .16); border: 1px solid rgba(99, 102, 241, .35); color: #C7D2FE; flex-shrink: 0; }
.oa-explanation { margin-top: 12px; padding: 12px 14px; border-radius: 10px; background: rgba(99, 102, 241, .09); border-left: 3px solid var(--indigo); font-size: .90rem; color: #CBD5E1; line-height: 1.5; }
.oa-alert { border-radius: 12px; padding: 13px 16px; margin-bottom: 12px; border: 1px solid var(--border); }
.oa-alert-title { font-weight: 700; font-size: .92rem; margin-bottom: 4px; }
.oa-alert-body { font-size: .88rem; color: #CBD5E1; line-height: 1.45; }
.oa-progress-wrap { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; margin-bottom: 14px; }
.oa-progress-head { display: flex; justify-content: space-between; font-size: .80rem; color: #CBD5E1; margin-bottom: 8px; }
.oa-progress-track { width: 100%; height: 8px; background: var(--bg); border-radius: 999px; overflow: hidden; border: 1px solid rgba(255, 255, 255, .08); }
.oa-progress-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--indigo) 0%, var(--mint) 100%); transition: width .35s ease; }
.oa-ring-card { display: flex; align-items: center; gap: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; min-width: 0; }
.oa-engine-note { font-size: .82rem; color: var(--muted); line-height: 1.4; margin: 6px 0 10px 0; }
.oa-gate-hero { text-align: center; max-width: 720px; margin: 12px auto 26px auto; }
.oa-gate-title { font-size: 2.15rem; font-weight: 800; letter-spacing: -.03em; color: #F8FAFC; margin: 10px 0 8px 0; line-height: 1.15; }
.oa-gate-sub { font-size: 1.05rem; color: var(--muted); line-height: 1.5; margin: 0; }
.oa-portal-card { background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 24px 24px 20px; min-height: 245px; transition: border-color .18s ease, transform .18s ease; }
.oa-portal-card:hover { border-color: rgba(99, 102, 241, .75); transform: translateY(-2px); }
.oa-portal-card.is-student:hover { border-color: rgba(16, 185, 129, .75); }
.oa-portal-icon { width: 44px; height: 44px; border-radius: 12px; display: inline-flex; align-items: center; justify-content: center; margin-bottom: 14px; }
.oa-portal-title { font-size: 1.28rem; font-weight: 700; color: #F8FAFC; margin: 0 0 8px 0; }
.oa-portal-desc { font-size: .94rem; color: #CBD5E1; line-height: 1.5; margin: 0 0 14px 0; }
.oa-portal-list { margin: 0; padding-left: 18px; color: var(--muted); font-size: .86rem; line-height: 1.65; }
.oa-sidebar-profile { background: rgba(255, 255, 255, .03); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; margin: 8px 0 10px 0; }
.oa-code-chip { display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 8px; background: rgba(99, 102, 241, .16); border: 1px solid rgba(99, 102, 241, .45); color: #C7D2FE; font-family: 'JetBrains Mono', ui-monospace, monospace; font-size: .84rem; font-weight: 700; letter-spacing: .04em; }
.oa-chunk-excerpt { background: #0B1220; border: 1px solid rgba(99, 102, 241, .30); border-radius: 10px; padding: 12px 14px; font-size: .86rem; line-height: 1.58; color: #CBD5E1; margin-top: 8px; white-space: pre-wrap; word-break: break-word; }
.oa-quote-hl { background: rgba(16, 185, 129, .24); color: #ECFDF5; border-bottom: 2px solid #10B981; border-radius: 4px; padding: 1px 4px; font-weight: 600; }
.oa-audit-box { background: #0E1525; border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; margin-top: 10px; }
.oa-hint-card { background: rgba(99, 102, 241, .08); border: 1px solid rgba(99, 102, 241, .35); border-radius: 11px; padding: 11px 14px; margin-top: 8px; }
.oa-hint-card.is-unavailable { background: rgba(148, 163, 184, .08); border-color: rgba(148, 163, 184, .28); }
.oa-signal-note { margin-top: 8px; padding: 9px 12px; border-radius: 9px; background: rgba(16, 185, 129, .08); border: 1px solid rgba(16, 185, 129, .24); font-size: .85rem; color: #CBD5E1; line-height: 1.45; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: .01ms !important; animation-duration: .01ms !important; } }
</style>
""".strip()


def _compact_html(raw: str) -> str:
    """Dedent, drop blank lines, and left-align HTML for single-call st.markdown."""
    dedented = textwrap.dedent(raw).strip()
    return "\n".join(line.lstrip() for line in dedented.splitlines() if line.strip())


def _format_rich_text(text: Any) -> str:
    """HTML-escape dynamic text first, then render `inline code` spans safely."""
    escaped = html.escape(str(text))
    return re.sub(
        r"`([^`]+)`",
        r'<code class="oa-inline-code">\1</code>',
        escaped,
    )


def _kind_style(kind: str) -> dict[str, str]:
    normalized = _ACCENT_TO_KIND.get(kind, kind)
    return _STATUS_KINDS.get(normalized, _STATUS_KINDS["info"])


def _q_field(question: Any, field: str) -> Any:
    if isinstance(question, Mapping):
        return question.get(field)
    return getattr(question, field)


def inject_css() -> None:
    """Inject additive Obsidian Academic CSS via a single st.markdown call."""
    st.markdown(_compact_html(_ADDITIVE_CSS), unsafe_allow_html=True)


def render_status_pill(text: str, kind: str = "info") -> str:
    """Return a status pill (`live`, `mock`, `valid`, `info`, `warn`, `error`)."""
    palette = _kind_style(kind)
    return (
        f'<span class="oa-pill" style="color:{palette["fg"]};'
        f'background:{palette["bg"]};border:1px solid {palette["border"]};">'
        f"{html.escape(text)}</span>"
    )


def render_page_header(
    title: str = "QuizForge AI",
    subtitle: str = "Faculty & Student Assessment Studio — structured MCQs with Pydantic v2 validation.",
    eyebrow: str = "OBSIDIAN ACADEMIC",
    pills_html: str = "",
) -> str:
    """Return a compact workspace page header with eyebrow, title, subtitle, and pills."""
    pills_block = f'<div class="oa-pill-row">{pills_html}</div>' if pills_html else ""
    return _compact_html(
        f"""
        <div class="oa-header">
          <div class="oa-header-top">
            <div>
              <div class="oa-eyebrow">{html.escape(eyebrow)}</div>
              <h1 class="oa-page-title">{html.escape(title)}</h1>
              <p class="oa-page-sub">{_format_rich_text(subtitle)}</p>
            </div>
            {pills_block}
          </div>
        </div>
        """
    )


def render_hero(
    title: str = "QuizForge AI",
    subtitle: str = "Faculty & Student Assessment Studio — structured MCQs with Pydantic v2 validation.",
    eyebrow: str = "OBSIDIAN ACADEMIC",
    pills_html: str = "",
) -> str:
    """Backwards-compatible alias delegating to the compact `render_page_header`."""
    return render_page_header(title=title, subtitle=subtitle, eyebrow=eyebrow, pills_html=pills_html)


def render_kpi_card(
    label: str,
    value: str,
    hint: str = "",
    accent: str = "indigo",
) -> str:
    """Return a Bento KPI card with top accent stripe and readable contrast."""
    palette = _kind_style(accent)
    hint_html = f'<div class="oa-kpi-hint">{_format_rich_text(hint)}</div>' if hint else ""
    return _compact_html(
        f"""
        <div class="oa-kpi-card" style="border-top:2px solid {palette['solid']};">
          <div class="oa-kpi-label">{html.escape(label)}</div>
          <div class="oa-kpi-value">{html.escape(value)}</div>
          {hint_html}
        </div>
        """
    )


def render_kpi_grid(cards: Sequence[str], *, cols: int = 0) -> str:
    """Wrap KPI card HTML strings in a responsive CSS Grid that avoids narrow wrapping."""
    grid_cls = "oa-kpi-grid"
    if cols == 4:
        grid_cls = "oa-kpi-grid cols-4"
    elif cols == 5:
        grid_cls = "oa-kpi-grid cols-5"
    inner = "".join(card for card in cards if card)
    return _compact_html(f'<div class="{grid_cls}">{inner}</div>')


def render_results_summary(percentage: float, tier: str, cards: Sequence[str]) -> str:
    """Render the score ring beside a flexible KPI card grid in a single HTML call."""
    ring_html = render_score_ring(percentage, tier)
    inner = "".join(card for card in cards if card)
    return _compact_html(
        f'<div class="oa-results-grid">{ring_html}<div class="oa-results-kpis">{inner}</div></div>'
    )


def render_alert(kind: str, title: str, body: str) -> str:
    """Return an inline status/error/notice alert card."""
    palette = _kind_style(kind)
    return _compact_html(
        f"""
        <div class="oa-alert" style="border-left:3px solid {palette['solid']};background:{palette['bg']};">
          <div class="oa-alert-title" style="color:{palette['fg']};">{html.escape(title)}</div>
          <div class="oa-alert-body">{_format_rich_text(body)}</div>
        </div>
        """
    )


def render_question_card(
    index: int,
    total: int,
    q: Any,
    difficulty: str,
    show_answer: bool = False,
    show_options: bool = True,
) -> str:
    """Return a bordered question card; keeps answers hidden unless `show_answer=True`."""
    question_text = str(_q_field(q, "question_text"))
    correct_opt = str(_q_field(q, "correct_option")).strip().upper()
    explanation = str(_q_field(q, "explanation") or "")

    diff_kind = "valid" if difficulty == "Easy" else "warn"
    badges = render_status_pill(difficulty, kind=diff_kind)
    if show_answer:
        badges += " " + render_status_pill(f"✓ Key: {correct_opt}", kind="valid")

    options_html = ""
    if show_options:
        opt_rows: list[str] = []
        for letter in ("A", "B", "C", "D"):
            opt_val = _q_field(q, f"option_{letter.lower()}")
            is_key = show_answer and letter == correct_opt
            cls = "oa-opt-item is-correct" if is_key else "oa-opt-item"
            tag = '<span class="oa-opt-tag">✓ Correct</span>' if is_key else ""
            opt_rows.append(
                f'<div class="{cls}"><span class="oa-keycap">{letter}</span>'
                f'<span class="oa-opt-body">{_format_rich_text(opt_val)}{tag}</span></div>'
            )
        options_html = f'<div class="oa-opt-grid">{"".join(opt_rows)}</div>'

    explanation_html = ""
    if show_answer and explanation:
        explanation_html = (
            f'<div class="oa-explanation"><strong>Faculty Rationale:</strong> '
            f"{_format_rich_text(explanation)}</div>"
        )

    return _compact_html(
        f"""
        <div class="oa-card">
          <div class="oa-q-header">
            <span class="oa-q-num">QUESTION {index:02d} / {total:02d}</span>
            <div class="oa-pill-row">{badges}</div>
          </div>
          <div class="oa-q-text">{_format_rich_text(question_text)}</div>
          {options_html}
          {explanation_html}
        </div>
        """
    )


def render_review_card(
    index: int,
    q: Any,
    chosen: str | None,
    correct_option: str,
    *,
    show_personal_signals: bool = True,
) -> str:
    """Return a graded review card with both color accents and explicit text/icon tags."""
    question_text = str(_q_field(q, "question_text"))
    explanation = str(_q_field(q, "explanation") or "")
    norm_chosen = chosen.strip().upper() if isinstance(chosen, str) and chosen.strip() else None
    norm_correct = correct_option.strip().upper()

    is_unanswered = norm_chosen is None
    is_correct = (not is_unanswered) and (norm_chosen == norm_correct)

    if is_correct:
        status_pill = render_status_pill("✓ Correct", kind="valid")
        accent = "#10B981"
    elif is_unanswered:
        status_pill = render_status_pill("• Unanswered", kind="warn")
        accent = "#F59E0B"
    else:
        status_pill = render_status_pill("✕ Incorrect", kind="error")
        accent = "#F43F5E"

    chosen_label = f"Selected: {norm_chosen}" if norm_chosen else "Selected: Not answered"
    pills = (
        status_pill
        + " "
        + render_status_pill(chosen_label, kind="info")
        + " "
        + render_status_pill(f"Correct: {norm_correct}", kind="valid")
    )

    extra_blocks = ""
    if show_personal_signals and isinstance(q, Mapping):
        err_cls = str(q.get("error_class") or "").strip().lower()
        sig_meta = q.get("error_signal_meta") if isinstance(q.get("error_signal_meta"), Mapping) else None
        if err_cls and err_cls != "unclassified" and sig_meta:
            sig_tone = str(sig_meta.get("tone") or "info")
            sig_kind = "error" if sig_tone == "rose" else ("valid" if sig_tone == "mint" else "warn")
            pills += " " + render_status_pill(str(sig_meta.get("label") or err_cls), kind=sig_kind)

        misc_verified = bool(q.get("misconception_verified"))
        misc_lbl = str(q.get("misconception_label") or "unclassified").strip()
        if not is_correct and not is_unanswered and misc_verified and misc_lbl and misc_lbl != "unclassified":
            pills += " " + render_status_pill(f"Misconception: {misc_lbl}", kind="error")

        if "hint_level" in q or "awarded_credit" in q:
            rung_lvl = int(q.get("hint_level") or 0)
            credit_pts = float(q.get("awarded_credit") or 0.0)
            conf_val = q.get("confidence")
            t_sec = float(q.get("time_seconds") or 0.0)
            rung_txt = f"Hint: Rung {rung_lvl}" if rung_lvl > 0 else "Hint: None"
            pills += " " + render_status_pill(f"Credit: {credit_pts:.2f} pts", kind="live" if credit_pts > 0 else "slate")
            pills += " " + render_status_pill(rung_txt, kind="warn" if rung_lvl > 0 else "valid")
            if conf_val:
                pills += " " + render_status_pill(f"Confidence: {str(conf_val).title()}", kind="info")
            if t_sec > 0:
                pills += " " + render_status_pill(f"Focus Time: {t_sec:.1f}s", kind="info")

        if not is_correct and not is_unanswered:
            tempt = str(q.get("misconception_description") or "").strip()
            corr_plain = str(q.get("misconception_correction") or "").strip()
            if tempt or corr_plain or (misc_verified and misc_lbl != "unclassified"):
                autopsy_parts: list[str] = []
                if misc_verified and misc_lbl != "unclassified":
                    autopsy_parts.append(f"<strong>Pattern ({html.escape(misc_lbl)}):</strong>")
                if tempt:
                    autopsy_parts.append(f"<span>Why tempting: {_format_rich_text(tempt)}</span>")
                if corr_plain:
                    autopsy_parts.append(f"<span>Correction: {_format_rich_text(corr_plain)}</span>")
                extra_blocks += (
                    '<div class="oa-signal-note" style="background:rgba(244,63,94,.08);border-color:rgba(244,63,94,.30);">'
                    f'<strong>Personal Mistake Autopsy:</strong> {" ".join(autopsy_parts)}</div>'
                )

        next_step = str(q.get("next_step_feedback") or "").strip()
        if next_step:
            extra_blocks += (
                '<div class="oa-signal-note"><strong>Suggested Next Action:</strong> '
                f"{_format_rich_text(next_step)}</div>"
            )

    ev_quote_val = str(q.get("misconception_quote") or q.get("evidence_quote") or "").strip() if isinstance(q, Mapping) else ""
    if ev_quote_val:
        src_name = str((q.get("misconception_source_file") if q.get("misconception_quote") else q.get("evidence_source")) or "").strip()
        src_loc = str((q.get("misconception_locator") if q.get("misconception_quote") else q.get("evidence_locator")) or "").strip()
        cite_hdr = " · ".join(p for p in (src_name, src_loc) if p) or "Course Notes"
        extra_blocks += (
            '<div class="oa-signal-note" style="background:rgba(99,102,241,.07);border-color:rgba(99,102,241,.28);">'
            f"<strong>Source Passage ({html.escape(cite_hdr)}):</strong> "
            f'&ldquo;{_format_rich_text(ev_quote_val)}&rdquo;</div>'
        )

    opt_rows: list[str] = []
    for letter in ("A", "B", "C", "D"):
        opt_val = _q_field(q, f"option_{letter.lower()}")
        extra_cls = ""
        tag = ""
        if letter == norm_correct:
            extra_cls = " is-correct"
            tag = (
                '<span class="oa-opt-tag">✓ Correct · Your Answer</span>'
                if is_correct
                else '<span class="oa-opt-tag">✓ Correct</span>'
            )
        elif letter == norm_chosen and not is_correct:
            extra_cls = " is-wrong"
            tag = '<span class="oa-opt-tag">✕ Your Answer</span>'
        opt_rows.append(
            f'<div class="oa-opt-item{extra_cls}"><span class="oa-keycap">{letter}</span>'
            f'<span class="oa-opt-body">{_format_rich_text(opt_val)}{tag}</span></div>'
        )

    return _compact_html(
        f"""
        <div class="oa-card" style="border-left:3px solid {accent};">
          <div class="oa-q-header">
            <span class="oa-q-num">Q{index:02d}</span>
            <div class="oa-pill-row">{pills}</div>
          </div>
          <div class="oa-q-text">{_format_rich_text(question_text)}</div>
          <div class="oa-opt-grid">{"".join(opt_rows)}</div>
          <div class="oa-explanation"><strong>Explanation:</strong> {_format_rich_text(explanation)}</div>
          {extra_blocks}
        </div>
        """
    )


def render_score_ring(percentage: float, tier: str) -> str:
    """Return an inline SVG circular accuracy ring paired with the Mastery Tier pill."""
    tier_kind = "valid" if tier == "Mastery" else ("live" if tier == "Proficient" else "warn")
    palette = _kind_style(tier_kind)
    radius = 38
    circumference = 2 * 3.14159265 * radius
    clamped = max(0.0, min(100.0, float(percentage)))
    dash_offset = circumference * (1.0 - clamped / 100.0)
    pill_html = render_status_pill(tier, kind=tier_kind)

    return _compact_html(
        f"""
        <div class="oa-ring-card">
          <svg width="92" height="92" viewBox="0 0 96 96" style="flex-shrink:0;" aria-label="Score ring">
            <circle cx="48" cy="48" r="{radius}" fill="none" stroke="rgba(255,255,255,.10)" stroke-width="8" />
            <circle cx="48" cy="48" r="{radius}" fill="none" stroke="{palette['solid']}" stroke-width="8" stroke-linecap="round" stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{dash_offset:.2f}" transform="rotate(-90 48 48)" />
            <text x="48" y="53" text-anchor="middle" fill="#F8FAFC" font-size="17" font-weight="800" class="oa-mono">{clamped:.0f}%</text>
          </svg>
          <div>
            <div class="oa-kpi-label">Mastery Tier</div>
            <div class="oa-kpi-value" style="margin-bottom:8px;">{clamped:.1f}%</div>
            {pill_html}
          </div>
        </div>
        """
    )


def render_progress_bar(completed: int, total: int, label: str = "Progress") -> str:
    """Return a slim animated completion progress bar."""
    pct = round((completed / total) * 100.0, 1) if total > 0 else 0.0
    return _compact_html(
        f"""
        <div class="oa-progress-wrap">
          <div class="oa-progress-head">
            <span>{html.escape(label)}</span>
            <span>{completed} / {total} ({pct:.0f}%)</span>
          </div>
          <div class="oa-progress-track">
            <div class="oa-progress-fill" style="width:{pct}%;"></div>
          </div>
        </div>
        """
    )


def render_sidebar_brand(
    role_subtitle: str = "Faculty & Student Assessment Studio",
) -> str:
    """Return a compact, quiet QuizForge AI header block for the navigation sidebar."""
    return _compact_html(
        f"""
        <div class="oa-sidebar-brand">
          <div class="oa-eyebrow" style="margin-bottom:3px;">OBSIDIAN ACADEMIC</div>
          <div class="oa-sidebar-title">QuizForge AI</div>
          <div class="oa-sidebar-sub">{html.escape(role_subtitle)}</div>
        </div>
        """
    )


def render_portal_welcome() -> str:
    """Return the centered Brand + Role Selection header block."""
    demo_pill = render_status_pill("Demonstration Mode — Simulated Profiles", kind="info")
    return _compact_html(
        f"""
        <div class="oa-gate-hero">
          <div style="margin-bottom:10px;">
            <span class="oa-eyebrow" style="margin-right:10px;">QUIZFORGE AI · UNIVERSITY ASSESSMENT PLATFORM</span>
            {demo_pill}
          </div>
          <h1 class="oa-gate-title">Welcome to QuizForge AI</h1>
          <p class="oa-gate-sub">One platform for creating, delivering and understanding assessments.</p>
        </div>
        """
    )


def render_portal_card(
    role_kind: str,
    eyebrow: str,
    title: str,
    description: str,
    bullets: Sequence[str],
) -> str:
    """Return a high-contrast role portal card with SVG icon and capability list."""
    is_student = role_kind == "student"
    card_cls = "oa-portal-card is-student" if is_student else "oa-portal-card"
    accent_bg = "rgba(16, 185, 129, .14)" if is_student else "rgba(99, 102, 241, .16)"
    accent_border = "rgba(16, 185, 129, .40)" if is_student else "rgba(99, 102, 241, .45)"
    stroke_color = "#34D399" if is_student else "#A5B4FC"
    pill_kind = "valid" if is_student else "live"

    icon_svg = (
        f'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="{stroke_color}" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        + (
            '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>'
            if is_student
            else '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 18v3"/><path d="M7 9h10"/><path d="M7 13h6"/>'
        )
        + "</svg>"
    )

    items_html = "".join(f"<li>{html.escape(b)}</li>" for b in bullets)
    return _compact_html(
        f"""
        <div class="{card_cls}">
          <div class="oa-portal-icon" style="background:{accent_bg};border:1px solid {accent_border};">
            {icon_svg}
          </div>
          <div style="margin-bottom:8px;">{render_status_pill(eyebrow, kind=pill_kind)}</div>
          <div class="oa-portal-title">{html.escape(title)}</div>
          <p class="oa-portal-desc">{html.escape(description)}</p>
          <ul class="oa-portal-list">{items_html}</ul>
        </div>
        """
    )


def render_sidebar_profile_card(name: str, role_label: str, hint: str) -> str:
    """Return a compact simulated profile badge block for sidebar footers."""
    return _compact_html(
        f"""
        <div class="oa-sidebar-profile">
          <div class="oa-eyebrow" style="margin-bottom:3px;">{html.escape(role_label)}</div>
          <div style="font-weight:700;color:#F8FAFC;font-size:.94rem;">{html.escape(name)}</div>
          <div style="font-size:.78rem;color:#A5B4C8;margin-top:2px;">{html.escape(hint)}</div>
        </div>
        """
    )


def render_receipt_badge(
    evidence_status: str | None,
    review_status: str | None = None,
    verification_method: str | None = None,
) -> str:
    """Render one of the 4 official Feature 2 Receipt badge states safely."""
    ev = str(evidence_status or "")
    rev = str(review_status or "")
    vm = str(verification_method or "")
    if (rev == "approved" and ev in ("faculty_approved", "evidence_verified")) or ev == "faculty_approved":
        return render_status_pill("Receipt: Faculty approved", kind="valid")
    if ev == "evidence_verified" or vm == "exact_substring":
        return render_status_pill("Receipt: Evidence verified", kind="live")
    if ev == "evidence_failed":
        return render_status_pill("Receipt: Evidence check failed", kind="error")
    return render_status_pill("Receipt: Evidence missing", kind="warn")


def render_provenance_badge(provenance: str | None, review_status: str | None = None) -> str:
    """Render question provenance badge (`Bank`, `AI Draft`, `AI Verified`, `Faculty Approved`)."""
    prov = str(provenance or "ai_draft")
    rev = str(review_status or "needs_review")
    if prov == "bank_import":
        return render_status_pill("Provenance: Bank", kind="info")
    if prov == "faculty" or (rev == "approved" and prov in ("ai_verified", "ai_draft")):
        return render_status_pill("Provenance: Faculty Approved", kind="valid")
    if prov == "ai_verified":
        return render_status_pill("Provenance: AI Verified", kind="live")
    return render_status_pill("Provenance: AI Draft", kind="mock")


def render_highlighted_excerpt(
    chunk_content: str,
    evidence_quote: str,
    *,
    highlight_start: int | None = None,
    highlight_end: int | None = None,
    source_label: str = "",
    archived: bool = False,
) -> str:
    """Render HTML-escaped source chunk excerpt with verbatim `<mark>` quote highlight."""
    raw = str(chunk_content or "")
    if not raw:
        return render_alert("warn", "Source Excerpt Unavailable", "No stored chunk text was found.")

    if highlight_start is not None and highlight_end is not None and 0 <= highlight_start < highlight_end <= len(raw):
        pre = html.escape(raw[:highlight_start])
        hit = html.escape(raw[highlight_start:highlight_end])
        post = html.escape(raw[highlight_end:])
        body_html = f'{pre}<mark class="oa-quote-hl">{hit}</mark>{post}'
        status_note = render_status_pill("Verbatim Match Highlighted", kind="valid")
    else:
        body_html = html.escape(raw)
        status_note = render_status_pill("Quote Mismatch — Highlight Unavailable", kind="error")

    arch_pill = f" {render_status_pill('Archived Source', kind='info')}" if archived else ""
    src_pill = f" {render_status_pill(source_label, kind='info')}" if source_label else ""
    quote_preview = (
        f'<div style="font-size:.82rem;color:#94A3B8;margin-top:6px;">'
        f'Cited Quote: <code class="oa-inline-code">{html.escape(str(evidence_quote or "")[:240])}</code></div>'
    )
    return _compact_html(
        f"""
        <div style="margin-top:6px;">
          <div class="oa-pill-row" style="margin-bottom:4px;">{status_note}{src_pill}{arch_pill}</div>
          <div class="oa-chunk-excerpt">{body_html}</div>
          {quote_preview}
        </div>
        """
    )


def render_audit_score_card(audit: Mapping[str, Any] | None) -> str:
    """Render compact Audit Mode + Quality Score bar without hiding low scores behind green."""
    if not audit:
        return render_alert(
            "info",
            "Not Yet Audited",
            "Run grounded generation or audit check to compute the 10-dimension rubric score.",
        )

    score = float(audit.get("quality_score") or 0.0)
    verdict = str(audit.get("verdict") or "revise")
    mode = str(audit.get("audit_mode") or "RULE-BASED")
    model = str(audit.get("auditor_model") or "rule-based-v1")
    pass_th = float(audit.get("pass_threshold") or 75.0)
    blockers = list(audit.get("deterministic_blockers") or [])

    verdict_kind = "valid" if verdict == "pass" else ("warn" if verdict == "revise" else "error")
    mode_kind = "live" if mode == "AI_AUDITED" else "mock"
    bar_color = "#10B981" if verdict == "pass" else ("#F59E0B" if verdict == "revise" else "#F43F5E")
    blocker_html = (
        "".join(
            f'<div style="color:#FDA4AF;font-size:.82rem;margin-top:4px;">⛔ {html.escape(str(b))}</div>'
            for b in blockers
        )
        if blockers
        else ""
    )

    return _compact_html(
        f"""
        <div class="oa-audit-box">
          <div class="oa-pill-row" style="justify-content:space-between;align-items:center;">
            <div>
              {render_status_pill(f'Audit: {mode}', kind=mode_kind)}
              {render_status_pill(f'Verdict: {verdict.upper()}', kind=verdict_kind)}
              {render_status_pill(f'Model: {model[:28]}', kind='info')}
            </div>
            <div style="font-family:'JetBrains Mono',monospace;font-weight:700;color:#F8FAFC;font-size:.95rem;">
              {score:.1f} / 100 <span style="font-size:.75rem;color:#94A3B8;">(pass ≥ {pass_th:.0f})</span>
            </div>
          </div>
          <div class="oa-progress-track" style="margin-top:8px;">
            <div style="height:100%;width:{max(0.0, min(100.0, score)):.1f}%;background:{bar_color};border-radius:999px;"></div>
          </div>
          {blocker_html}
        </div>
        """
    )


def render_hint_card(
    hint: Any,
    *,
    credit_weight: float | None = None,
) -> str:
    """Render one XSS-escaped progressive Hint Ladder rung card cleanly."""
    rung = int(_q_field(hint, "rung") if hasattr(hint, "rung") or isinstance(hint, Mapping) else 1)
    label = str(_q_field(hint, "rung_label") or f"Rung {rung}")
    text = str(_q_field(hint, "hint_text") or "")
    status = str(_q_field(hint, "validation_status") or "valid")
    fname = str(_q_field(hint, "source_filename") or "")
    loc = str(_q_field(hint, "source_locator") or "")
    elim = list(_q_field(hint, "eliminated_options") or [])

    if status == "unavailable":
        pills = (
            render_status_pill(f"Rung {rung} · {label}", kind="info")
            + " "
            + render_status_pill("Unavailable · No Credit Penalty", kind="warn")
        )
        return _compact_html(
            f"""
            <div class="oa-hint-card is-unavailable">
              <div class="oa-pill-row" style="margin-bottom:4px;">{pills}</div>
              <div style="font-size:.87rem;color:#CBD5E1;line-height:1.45;">{_format_rich_text(text)}</div>
            </div>
            """
        )

    status_pill = (
        render_status_pill("Safe Fallback Cue", kind="warn")
        if status == "replaced_safe_cue"
        else render_status_pill("Grounded & Leak-Checked ✓", kind="valid")
    )
    weight_pill = (
        " " + render_status_pill(f"Credit Cap: {credit_weight:.2f}×", kind="live")
        if credit_weight is not None
        else ""
    )
    cite_html = (
        f'<div style="font-size:.79rem;color:#94A3B8;margin-top:5px;">'
        f'Source: <code class="oa-inline-code">{html.escape(" · ".join(p for p in (fname, loc) if p))}</code></div>'
        if (fname or loc)
        else ""
    )
    elim_html = (
        f'<div style="margin-top:6px;">{render_status_pill(f"Ruled Out: {', '.join(str(x) for x in elim)}", kind="error")}</div>'
        if (rung == 3 and elim)
        else ""
    )
    return _compact_html(
        f"""
        <div class="oa-hint-card">
          <div class="oa-pill-row" style="margin-bottom:5px;">
            {render_status_pill(f'Rung {rung} · {label}', kind='live')}
            {status_pill}{weight_pill}
          </div>
          <div style="font-size:.90rem;color:#E5E7EB;line-height:1.5;">{_format_rich_text(text)}</div>
          {elim_html}
          {cite_html}
        </div>
        """
    )


