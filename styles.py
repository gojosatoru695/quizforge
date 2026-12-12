"""Obsidian Academic design system: CSS theme injection and sanitized HTML builders.

Provides the custom dark palette (`#0B0F19` canvas, `#111827` Bento cards,
Electric Indigo / Mint Emerald / Amber / Rose accents), Google Fonts
(`Plus Jakarta Sans` and `JetBrains Mono`), widget styling, and reusable HTML
card helpers (`render_hero`, `render_kpi_card`, `render_status_pill`,
`render_question_card`, `render_review_card`).
"""

from __future__ import annotations

import html
from typing import Mapping

import streamlit as st

_TONE_PALETTE: dict[str, dict[str, str]] = {
    "indigo": {
        "fg": "#A5B4FC",
        "solid": "#6366F1",
        "bg": "rgba(99, 102, 241, 0.14)",
        "border": "rgba(99, 102, 241, 0.42)",
    },
    "emerald": {
        "fg": "#34D399",
        "solid": "#10B981",
        "bg": "rgba(16, 185, 129, 0.14)",
        "border": "rgba(16, 185, 129, 0.42)",
    },
    "amber": {
        "fg": "#FBBF24",
        "solid": "#F59E0B",
        "bg": "rgba(245, 158, 11, 0.14)",
        "border": "rgba(245, 158, 11, 0.42)",
    },
    "rose": {
        "fg": "#FB7185",
        "solid": "#F43F5E",
        "bg": "rgba(244, 63, 94, 0.14)",
        "border": "rgba(244, 63, 94, 0.42)",
    },
    "slate": {
        "fg": "#CBD5E1",
        "solid": "#64748B",
        "bg": "rgba(148, 163, 184, 0.12)",
        "border": "rgba(148, 163, 184, 0.28)",
    },
}


def _compact_html(raw: str) -> str:
    """Strip leading indentation so CommonMark never parses HTML as code blocks."""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def _tone(name: str) -> dict[str, str]:
    return _TONE_PALETTE.get(name, _TONE_PALETTE["indigo"])


def mastery_tone(tier: str) -> str:
    """Map mastery tier label to its Obsidian Academic accent tone."""
    if tier == "Mastery":
        return "emerald"
    if tier == "Proficient":
        return "indigo"
    return "amber"


def inject_custom_css() -> None:
    """Inject Google Fonts and full Obsidian Academic stylesheet into Streamlit."""
    fonts_markup = _compact_html(
        """
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
        <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
        """
    )

    css_markup = """
<style>
:root {
  --oa-bg: #0B0F19;
  --oa-surface: #111827;
  --oa-surface-elevated: #161F33;
  --oa-border: rgba(255, 255, 255, 0.08);
  --oa-text: #F8FAFC;
  --oa-muted: #94A3B8;
  --oa-indigo: #6366F1;
  --oa-indigo-deep: #4F46E5;
  --oa-emerald: #10B981;
  --oa-amber: #F59E0B;
  --oa-rose: #F43F5E;
}

/* Global canvas & typography */
html, body, .stApp, [data-testid="stAppViewContainer"] {
  background: radial-gradient(ellipse 85% 45% at 50% -8%, rgba(99, 102, 241, 0.14), transparent 68%), #0B0F19 !important;
  color: var(--oa-text) !important;
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif !important;
}

[data-testid="stMainBlockContainer"] {
  padding-top: 1.5rem !important;
  padding-bottom: 3rem !important;
  max-width: 1320px !important;
}

h1, h2, h3, h4, p, span, label, div {
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

code, pre, .oa-mono, [data-testid="stJson"] * {
  font-family: 'JetBrains Mono', monospace !important;
}

/* Hide default Streamlit chrome while preserving sidebar toggle control */
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stStatusWidget"] {
  display: none !important;
}
[data-testid="stHeader"] {
  background: transparent !important;
  border: none !important;
}
[data-testid="stToolbar"] > div:not(:has([data-testid="stExpandSidebarButton"])) {
  visibility: hidden;
}

/* Sidebar Control Center */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0E1322 0%, #090D16 100%) !important;
  border-right: 1px solid var(--oa-border) !important;
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
  color: #CBD5E1;
}

/* Scoped Bento Panels (native Streamlit containers with key prefix `bento_panel_`) */
[class*="st-key-bento_panel_"] {
  background: var(--oa-surface) !important;
  border: 1px solid var(--oa-border) !important;
  border-radius: 14px !important;
  padding: 20px 22px !important;
  transition: border-color 0.2s ease, box-shadow 0.2s ease !important;
}
[class*="st-key-bento_panel_"]:hover {
  border-color: rgba(99, 102, 241, 0.45) !important;
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.45) !important;
}

/* Top Workspace Navigation Pills */
.st-key-workspace_nav [role="radiogroup"] {
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: wrap !important;
  gap: 8px !important;
  background: rgba(17, 24, 39, 0.85) !important;
  border: 1px solid var(--oa-border) !important;
  border-radius: 14px !important;
  padding: 6px !important;
  margin-bottom: 1rem !important;
}
.st-key-workspace_nav [role="radiogroup"] > label {
  flex: 1 1 180px !important;
  justify-content: center !important;
  margin: 0 !important;
  padding: 10px 14px !important;
  border-radius: 10px !important;
  border: 1px solid transparent !important;
  background: transparent !important;
  transition: all 0.18s ease !important;
  cursor: pointer !important;
}
.st-key-workspace_nav [role="radiogroup"] > label > div:first-child {
  display: none !important;
}
.st-key-workspace_nav [role="radiogroup"] > label p {
  font-size: 0.90rem !important;
  font-weight: 600 !important;
  color: var(--oa-muted) !important;
  margin: 0 !important;
}
.st-key-workspace_nav [role="radiogroup"] > label:hover {
  background: rgba(99, 102, 241, 0.10) !important;
  border-color: rgba(99, 102, 241, 0.30) !important;
}
.st-key-workspace_nav [role="radiogroup"] > label:has(input:checked) {
  background: linear-gradient(135deg, #6366F1 0%, #4F46E5 100%) !important;
  border-color: rgba(255, 255, 255, 0.16) !important;
  box-shadow: 0 6px 18px rgba(99, 102, 241, 0.35) !important;
}
.st-key-workspace_nav [role="radiogroup"] > label:has(input:checked) p {
  color: #FFFFFF !important;
}

/* Primary & Secondary CTA Buttons */
div.stButton > button[kind="primary"],
div[data-testid="stDownloadButton"] > button[kind="primary"] {
  background: linear-gradient(135deg, #6366F1 0%, #4F46E5 100%) !important;
  color: #FFFFFF !important;
  border: 1px solid rgba(255, 255, 255, 0.15) !important;
  border-radius: 10px !important;
  font-weight: 600 !important;
  padding: 0.58rem 1.15rem !important;
  box-shadow: 0 6px 20px rgba(99, 102, 241, 0.30) !important;
  transition: transform 0.16s ease, box-shadow 0.16s ease, filter 0.16s ease !important;
}
div.stButton > button[kind="primary"]:hover,
div[data-testid="stDownloadButton"] > button[kind="primary"]:hover {
  transform: translateY(-1px) !important;
  box-shadow: 0 10px 26px rgba(99, 102, 241, 0.45) !important;
  filter: brightness(1.06) !important;
}

div.stButton > button[kind="secondary"],
div[data-testid="stDownloadButton"] > button[kind="secondary"] {
  background: #131B2E !important;
  color: #E2E8F0 !important;
  border: 1px solid rgba(255, 255, 255, 0.10) !important;
  border-radius: 10px !important;
  font-weight: 500 !important;
  transition: all 0.16s ease !important;
}
div.stButton > button[kind="secondary"]:hover,
div[data-testid="stDownloadButton"] > button[kind="secondary"]:hover {
  border-color: #6366F1 !important;
  background: #1A243D !important;
  color: #FFFFFF !important;
  transform: translateY(-1px) !important;
}

/* Custom Radio Option Cards inside Student Arena */
[class*="st-key-quiz_choice_"] [role="radiogroup"] {
  display: flex !important;
  flex-direction: column !important;
  gap: 10px !important;
}
[class*="st-key-quiz_choice_"] [role="radiogroup"] > label {
  background: #0F1627 !important;
  border: 1px solid rgba(255, 255, 255, 0.08) !important;
  border-radius: 12px !important;
  padding: 14px 18px !important;
  margin: 0 !important;
  width: 100% !important;
  transition: transform 0.15s ease, border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease !important;
  cursor: pointer !important;
}
[class*="st-key-quiz_choice_"] [role="radiogroup"] > label:hover {
  background: #161F36 !important;
  border-color: rgba(99, 102, 241, 0.65) !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 6px 18px rgba(99, 102, 241, 0.14) !important;
}
[class*="st-key-quiz_choice_"] [role="radiogroup"] > label:has(input:checked) {
  background: rgba(99, 102, 241, 0.16) !important;
  border-color: #6366F1 !important;
  box-shadow: 0 0 0 1px rgba(99, 102, 241, 0.45), 0 8px 22px rgba(99, 102, 241, 0.18) !important;
}
[class*="st-key-quiz_choice_"] [role="radiogroup"] > label p {
  font-size: 0.96rem !important;
  line-height: 1.45 !important;
  color: #F1F5F9 !important;
}

/* Inputs, Selectboxes, Sliders, Expanders, DataFrames */
[data-testid="stTextInput"] input,
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
  background-color: #0D1322 !important;
  border: 1px solid rgba(255, 255, 255, 0.10) !important;
  border-radius: 10px !important;
  color: #F8FAFC !important;
}
[data-testid="stTextInput"] input:focus {
  border-color: #6366F1 !important;
  box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.25) !important;
}
[data-testid="stExpander"] {
  background: #111827 !important;
  border: 1px solid var(--oa-border) !important;
  border-radius: 14px !important;
}
[data-testid="stDataFrame"] {
  border: 1px solid var(--oa-border) !important;
  border-radius: 12px !important;
  overflow: hidden !important;
}

/* Custom HTML Component Styles */
.oa-hero {
  background: linear-gradient(135deg, rgba(17, 24, 39, 0.96) 0%, rgba(22, 31, 51, 0.92) 100%);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 22px 26px;
  margin-bottom: 18px;
  position: relative;
  overflow: hidden;
  box-shadow: 0 18px 40px rgba(2, 6, 23, 0.45);
}
.oa-hero::before {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  background: linear-gradient(90deg, #6366F1, #10B981, transparent);
}
.oa-hero-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.oa-eyebrow {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.11em;
  text-transform: uppercase;
  color: #A5B4FC;
  margin-bottom: 6px;
}
.oa-hero-title {
  font-size: 1.72rem;
  font-weight: 800;
  letter-spacing: -0.025em;
  color: #F8FAFC;
  margin: 0 0 6px 0;
  line-height: 1.2;
}
.oa-hero-sub {
  font-size: 0.95rem;
  color: #94A3B8;
  margin: 0;
  max-width: 780px;
  line-height: 1.5;
}
.oa-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.oa-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  border-radius: 999px;
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.73rem;
  font-weight: 600;
  letter-spacing: 0.03em;
  white-space: nowrap;
}

.oa-kpi-card {
  background: #111827;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 18px 20px;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
  position: relative;
  overflow: hidden;
  height: 100%;
}
.oa-kpi-card:hover {
  transform: translateY(-2px);
  border-color: #6366F1;
  box-shadow: 0 12px 28px rgba(99, 102, 241, 0.16);
}
.oa-kpi-label {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.72rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #94A3B8;
  margin-bottom: 8px;
}
.oa-kpi-value {
  font-size: 1.65rem;
  font-weight: 800;
  color: #F8FAFC;
  letter-spacing: -0.02em;
  line-height: 1.15;
}
.oa-kpi-delta {
  font-size: 0.80rem;
  color: #94A3B8;
  margin-top: 6px;
}

.oa-card {
  background: #111827;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 20px 22px;
  margin-bottom: 14px;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.oa-card:hover {
  transform: translateY(-1px);
  border-color: rgba(99, 102, 241, 0.55);
  box-shadow: 0 10px 26px rgba(2, 6, 23, 0.45);
}
.oa-q-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.oa-q-num {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.76rem;
  font-weight: 700;
  color: #A5B4FC;
  background: rgba(99, 102, 241, 0.14);
  border: 1px solid rgba(99, 102, 241, 0.35);
  border-radius: 8px;
  padding: 4px 10px;
}
.oa-q-text {
  font-size: 1.03rem;
  font-weight: 600;
  color: #F8FAFC;
  line-height: 1.55;
  margin-bottom: 12px;
}
.oa-opt-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
  margin-top: 10px;
}
.oa-opt-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  background: #0D1322;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 11px 13px;
  font-size: 0.90rem;
  color: #E2E8F0;
  line-height: 1.45;
}
.oa-opt-item.is-correct {
  background: rgba(16, 185, 129, 0.12);
  border-color: rgba(16, 185, 129, 0.55);
  color: #ECFDF5;
}
.oa-opt-item.is-wrong {
  background: rgba(244, 63, 94, 0.12);
  border-color: rgba(244, 63, 94, 0.55);
  color: #FFF1F2;
}
.oa-keycap {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.75rem;
  font-weight: 700;
  min-width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.07);
  color: #CBD5E1;
  flex-shrink: 0;
}
.oa-explanation {
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgba(99, 102, 241, 0.09);
  border-left: 3px solid #6366F1;
  font-size: 0.89rem;
  color: #CBD5E1;
  line-height: 1.5;
}

.oa-progress-wrap {
  background: #111827;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 12px 16px;
  margin-bottom: 14px;
}
.oa-progress-head {
  display: flex;
  justify-content: space-between;
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.78rem;
  color: #CBD5E1;
  margin-bottom: 8px;
}
.oa-progress-track {
  width: 100%;
  height: 9px;
  background: #0B0F19;
  border-radius: 999px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.06);
}
.oa-progress-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #6366F1 0%, #10B981 100%);
  transition: width 0.35s ease;
}

.oa-banner {
  border-radius: 12px;
  padding: 14px 18px;
  margin-bottom: 14px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background: #111827;
}
.oa-banner-title {
  font-weight: 700;
  font-size: 0.93rem;
  margin-bottom: 4px;
}
.oa-banner-body {
  font-size: 0.86rem;
  color: #CBD5E1;
  line-height: 1.45;
}

.oa-ring-card {
  display: flex;
  align-items: center;
  gap: 20px;
  background: #111827;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 18px 22px;
}
.oa-sidebar-brand {
  padding: 14px 14px 16px 14px;
  border-radius: 14px;
  background: linear-gradient(145deg, rgba(99, 102, 241, 0.16), rgba(17, 24, 39, 0.92));
  border: 1px solid rgba(99, 102, 241, 0.32);
  margin-bottom: 14px;
}
.oa-sidebar-mini-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin: 10px 0 12px 0;
}
.oa-sidebar-mini {
  background: #111827;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 10px 6px;
  text-align: center;
}
.oa-sidebar-mini-val {
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 1.05rem;
  font-weight: 700;
  color: #F8FAFC;
}
.oa-sidebar-mini-lbl {
  font-size: 0.68rem;
  color: #94A3B8;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
</style>
"""
    st.markdown(fonts_markup + css_markup, unsafe_allow_html=True)


def render_status_pill(label: str, tone: str = "indigo", icon: str = "") -> str:
    """Return a sanitized status badge pill (`LIVE LLM`, `MOCK MODE`, etc.)."""
    palette = _tone(tone)
    safe_label = html.escape(label)
    safe_icon = f"{html.escape(icon)} " if icon else ""
    return (
        f'<span class="oa-pill" style="color:{palette["fg"]};'
        f'background:{palette["bg"]};border:1px solid {palette["border"]};">'
        f"{safe_icon}{safe_label}</span>"
    )


def render_hero(
    title: str,
    subtitle: str,
    eyebrow: str = "OBSIDIAN ACADEMIC",
    badges_html: str = "",
) -> str:
    """Return a sleek editorial hero header block with optional right-aligned status pills."""
    safe_eyebrow = html.escape(eyebrow)
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    badges_block = f'<div class="oa-pill-row">{badges_html}</div>' if badges_html else ""
    return _compact_html(
        f"""
        <div class="oa-hero">
          <div class="oa-hero-top">
            <div>
              <div class="oa-eyebrow">{safe_eyebrow}</div>
              <h1 class="oa-hero-title">{safe_title}</h1>
              <p class="oa-hero-sub">{safe_subtitle}</p>
            </div>
            {badges_block}
          </div>
        </div>
        """
    )


def render_kpi_card(
    label: str,
    value: str,
    delta: str = "",
    tone: str = "indigo",
    icon: str = "",
) -> str:
    """Return a Bento KPI card with subtle accent bar and hover glow."""
    palette = _tone(tone)
    safe_label = html.escape(label)
    safe_value = html.escape(value)
    safe_icon = f"{html.escape(icon)} " if icon else ""
    delta_html = f'<div class="oa-kpi-delta">{html.escape(delta)}</div>' if delta else ""
    return _compact_html(
        f"""
        <div class="oa-kpi-card" style="border-top:2px solid {palette['solid']};">
          <div class="oa-kpi-label">{safe_icon}{safe_label}</div>
          <div class="oa-kpi-value">{safe_value}</div>
          {delta_html}
        </div>
        """
    )


def render_question_card(
    number: int,
    total: int,
    question_text: str,
    options: Mapping[str, str] | None = None,
    *,
    difficulty: str | None = None,
    show_answer_key: bool = False,
    correct_option: str | None = None,
    explanation: str | None = None,
    show_inline_options: bool = True,
) -> str:
    """Return a question card for Studio preview or active Student Arena prompt."""
    safe_q = html.escape(question_text)
    right_badges = ""
    if difficulty:
        diff_tone = "emerald" if difficulty == "Easy" else "amber"
        right_badges += render_status_pill(difficulty, tone=diff_tone)
    if show_answer_key and correct_option:
        right_badges += " " + render_status_pill(
            f"Key: {correct_option}", tone="emerald", icon="✓"
        )

    options_html = ""
    if show_inline_options and options:
        items_html: list[str] = []
        for letter in ("A", "B", "C", "D"):
            opt_text = html.escape(str(options.get(letter, "")))
            is_key = show_answer_key and correct_option == letter
            cls = "oa-opt-item is-correct" if is_key else "oa-opt-item"
            items_html.append(
                f'<div class="{cls}"><span class="oa-keycap">{letter}</span>'
                f"<span>{opt_text}</span></div>"
            )
        options_html = f'<div class="oa-opt-grid">{"".join(items_html)}</div>'

    explanation_html = ""
    if show_answer_key and explanation:
        explanation_html = (
            f'<div class="oa-explanation"><strong>Faculty Rationale:</strong> '
            f"{html.escape(explanation)}</div>"
        )

    return _compact_html(
        f"""
        <div class="oa-card">
          <div class="oa-q-header">
            <span class="oa-q-num">QUESTION {number:02d} / {total:02d}</span>
            <div class="oa-pill-row">{right_badges}</div>
          </div>
          <div class="oa-q-text">{safe_q}</div>
          {options_html}
          {explanation_html}
        </div>
        """
    )


def render_review_card(
    number: int,
    question_text: str,
    options: Mapping[str, str],
    selected_option: str | None,
    correct_option: str,
    explanation: str,
) -> str:
    """Return a color-coded post-attempt review card with rationale."""
    is_unanswered = not selected_option
    is_correct = (not is_unanswered) and (selected_option == correct_option)

    if is_correct:
        status_pill = render_status_pill("CORRECT", tone="emerald", icon="✓")
        border_accent = "rgba(16, 185, 129, 0.45)"
    elif is_unanswered:
        status_pill = render_status_pill("UNANSWERED", tone="amber", icon="•")
        border_accent = "rgba(245, 158, 11, 0.45)"
    else:
        status_pill = render_status_pill("INCORRECT", tone="rose", icon="✕")
        border_accent = "rgba(244, 63, 94, 0.45)"

    choice_summary = (
        f"Your Answer: {html.escape(selected_option)}"
        if selected_option
        else "Your Answer: Unanswered"
    )
    meta_pills = (
        status_pill
        + " "
        + render_status_pill(choice_summary, tone="slate")
        + " "
        + render_status_pill(f"Correct: {html.escape(correct_option)}", tone="emerald")
    )

    items_html: list[str] = []
    for letter in ("A", "B", "C", "D"):
        opt_text = html.escape(str(options.get(letter, "")))
        extra_cls = ""
        if letter == correct_option:
            extra_cls = " is-correct"
        elif letter == selected_option and not is_correct:
            extra_cls = " is-wrong"
        items_html.append(
            f'<div class="oa-opt-item{extra_cls}"><span class="oa-keycap">{letter}</span>'
            f"<span>{opt_text}</span></div>"
        )

    return _compact_html(
        f"""
        <div class="oa-card" style="border-left:3px solid {border_accent};">
          <div class="oa-q-header">
            <span class="oa-q-num">Q{number:02d}</span>
            <div class="oa-pill-row">{meta_pills}</div>
          </div>
          <div class="oa-q-text">{html.escape(question_text)}</div>
          <div class="oa-opt-grid">{"".join(items_html)}</div>
          <div class="oa-explanation"><strong>Explanation:</strong> {html.escape(explanation)}</div>
        </div>
        """
    )


def render_progress_bar(completed: int, total: int, label: str = "Progress") -> str:
    """Return an animated completion progress bar."""
    pct = round((completed / total) * 100.0, 1) if total > 0 else 0.0
    safe_label = html.escape(label)
    return _compact_html(
        f"""
        <div class="oa-progress-wrap">
          <div class="oa-progress-head">
            <span>{safe_label}</span>
            <span>{completed} / {total} ({pct:.0f}%)</span>
          </div>
          <div class="oa-progress-track">
            <div class="oa-progress-fill" style="width:{pct}%;"></div>
          </div>
        </div>
        """
    )


def render_score_ring(
    percentage: float,
    score: int,
    total: int,
    mastery_tier: str,
) -> str:
    """Return an SVG score ring + Mastery Tier card for results dashboards."""
    tier_tone = mastery_tone(mastery_tier)
    palette = _tone(tier_tone)
    radius = 40
    circumference = 2 * 3.14159265 * radius
    clamped_pct = max(0.0, min(100.0, float(percentage)))
    dash_offset = circumference * (1.0 - clamped_pct / 100.0)
    pill_html = render_status_pill(mastery_tier, tone=tier_tone)

    return _compact_html(
        f"""
        <div class="oa-ring-card">
          <svg width="104" height="104" viewBox="0 0 104 104" style="flex-shrink:0;">
            <circle cx="52" cy="52" r="{radius}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="9" />
            <circle cx="52" cy="52" r="{radius}" fill="none" stroke="{palette['solid']}" stroke-width="9" stroke-linecap="round" stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{dash_offset:.2f}" transform="rotate(-90 52 52)" />
            <text x="52" y="56" text-anchor="middle" fill="#F8FAFC" font-size="18" font-weight="800" font-family="JetBrains Mono, monospace">{clamped_pct:.0f}%</text>
          </svg>
          <div>
            <div class="oa-kpi-label">Assessment Mastery</div>
            <div class="oa-kpi-value" style="margin-bottom:8px;">{score} / {total} Correct</div>
            {pill_html}
          </div>
        </div>
        """
    )


def render_banner(title: str, body: str, tone: str = "amber") -> str:
    """Return a clean inline status/error banner with left accent stripe."""
    palette = _tone(tone)
    return _compact_html(
        f"""
        <div class="oa-banner" style="border-left:3px solid {palette['solid']};background:{palette['bg']};">
          <div class="oa-banner-title" style="color:{palette['fg']};">{html.escape(title)}</div>
          <div class="oa-banner-body">{html.escape(body)}</div>
        </div>
        """
    )


def render_sidebar_brand() -> str:
    """Return the QuizForge AI sidebar brand header block."""
    return _compact_html(
        """
        <div class="oa-sidebar-brand">
          <div class="oa-eyebrow" style="margin-bottom:4px;">OBSIDIAN ACADEMIC</div>
          <div style="font-size:1.28rem;font-weight:800;color:#F8FAFC;letter-spacing:-0.02em;">QuizForge AI</div>
          <div style="font-size:0.82rem;color:#94A3B8;margin-top:2px;">Faculty &amp; Student Assessment Studio</div>
        </div>
        """
    )


def render_sidebar_telemetry(quizzes: int, questions: int, attempts: int) -> str:
    """Return the 3-column SQLite live telemetry mini-card grid for the sidebar."""
    return _compact_html(
        f"""
        <div class="oa-sidebar-mini-grid">
          <div class="oa-sidebar-mini">
            <div class="oa-sidebar-mini-val">{quizzes}</div>
            <div class="oa-sidebar-mini-lbl">Quizzes</div>
          </div>
          <div class="oa-sidebar-mini">
            <div class="oa-sidebar-mini-val">{questions}</div>
            <div class="oa-sidebar-mini-lbl">Questions</div>
          </div>
          <div class="oa-sidebar-mini">
            <div class="oa-sidebar-mini-val">{attempts}</div>
            <div class="oa-sidebar-mini-lbl">Attempts</div>
          </div>
        </div>
        """
    )


def render_attempt_list_card(attempt: Mapping[str, object], is_selected: bool) -> str:
    """Return a sanitized summary card for a student attempt in History & Review."""
    aid = int(attempt["attempt_id"])  # type: ignore[arg-type]
    student_name = html.escape(str(attempt["student_name"]))
    subject = html.escape(str(attempt["subject"]))
    topic = html.escape(str(attempt["topic"]))
    difficulty = str(attempt["difficulty"])
    tier = str(attempt["mastery_badge"])
    score = int(attempt["score"])  # type: ignore[arg-type]
    total_q = int(attempt["total_questions"])  # type: ignore[arg-type]
    pct = float(attempt["percentage"])  # type: ignore[arg-type]
    attempted_at = html.escape(str(attempt["attempted_at"]))

    diff_pill = render_status_pill(
        difficulty, tone="emerald" if difficulty == "Easy" else "amber"
    )
    tier_pill = render_status_pill(tier, tone=mastery_tone(tier))
    border_style = (
        "border-color:#6366F1;box-shadow:0 0 0 1px rgba(99,102,241,0.4);"
        if is_selected
        else ""
    )

    return _compact_html(
        f"""
        <div class="oa-card" style="padding:14px 16px;margin-bottom:8px;{border_style}">
          <div class="oa-q-header" style="margin-bottom:6px;">
            <span style="font-weight:700;color:#F8FAFC;">#{aid} · {student_name}</span>
            <div class="oa-pill-row">{diff_pill} {tier_pill}</div>
          </div>
          <div style="font-size:0.87rem;color:#CBD5E1;margin-bottom:4px;">
            <strong>{subject}</strong> — {topic}
          </div>
          <div class="oa-mono" style="font-size:0.78rem;color:#94A3B8;">
            Score: {score}/{total_q} ({pct:.1f}%) · {attempted_at}
          </div>
        </div>
        """
    )
