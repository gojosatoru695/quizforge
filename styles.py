"""Obsidian Academic design system: additive CSS and sanitized HTML helpers.

All base colors, sidebar palette, and Google Fonts (`Plus Jakarta Sans` and
`JetBrains Mono`) are configured in `.streamlit/config.toml`. This module injects
short additive polish using only `data-testid` hooks verified in Streamlit
1.68.0's live DOM, and provides single-call, HTML-escaped component helpers.
"""

from __future__ import annotations

from collections.abc import Mapping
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

# Verified against Streamlit 1.68.0 live DOM (stLayoutWrapper, stButtonGroup, stBaseButton-*).
_ADDITIVE_CSS = """
<style>
:root {
  --bg: #0B0F19;
  --surface: #111827;
  --border: rgba(255, 255, 255, .08);
  --indigo: #6366F1;
  --mint: #10B981;
  --amber: #F59E0B;
  --rose: #F43F5E;
  --muted: #94A3B8;
}
[data-testid="stAppViewContainer"] {
  background: radial-gradient(ellipse 85% 45% at 50% -8%, rgba(99, 102, 241, 0.14), transparent 65%), var(--bg);
}
[data-testid="stMainBlockContainer"] { max-width: 1240px; padding-top: 1.5rem; padding-bottom: 3rem; }
[data-testid="stSidebar"] { border-right: 1px solid var(--border); }
[data-testid="stLayoutWrapper"]:has(> [data-testid="stVerticalBlock"][data-test-wrap="false"]) > [data-testid="stVerticalBlock"] {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 20px 22px;
  transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
}
[data-testid="stLayoutWrapper"]:has(> [data-testid="stVerticalBlock"][data-test-wrap="false"]) > [data-testid="stVerticalBlock"]:hover {
  transform: translateY(-2px);
  border-color: rgba(99, 102, 241, .55);
  box-shadow: 0 12px 28px rgba(2, 6, 23, .45);
}
[data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg, var(--indigo) 0%, #4F46E5 100%) !important;
  color: #FFFFFF !important;
  border: 1px solid rgba(255, 255, 255, .16) !important;
  box-shadow: 0 6px 20px rgba(99, 102, 241, .30);
  transition: transform .16s ease, box-shadow .16s ease, filter .16s ease;
}
[data-testid="stBaseButton-primary"]:hover { transform: translateY(-1px); box-shadow: 0 10px 24px rgba(99, 102, 241, .45); filter: brightness(1.06); }
[data-testid="stBaseButton-secondary"] {
  background: #161E31 !important;
  color: #E5E7EB !important;
  border: 1px solid rgba(255, 255, 255, .14) !important;
  transition: transform .16s ease, border-color .16s ease, background .16s ease;
}
[data-testid="stBaseButton-secondary"]:hover { border-color: var(--indigo) !important; background: #1C263E !important; transform: translateY(-1px); }
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][data-selected="true"] {
  background: linear-gradient(135deg, rgba(99, 102, 241, .28) 0%, rgba(79, 70, 229, .24) 100%) !important;
  border-color: var(--indigo) !important;
  color: #FFFFFF !important;
}
[class*="st-key-quiz_choice_"] [data-testid="stRadioGroup"] { display: flex; flex-direction: column; gap: 10px; width: 100%; }
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"] {
  width: 100%; background: #0E1525; border: 1px solid rgba(255, 255, 255, .10); border-radius: 12px; padding: 14px 18px;
  transition: transform .15s ease, border-color .15s ease, background .15s ease;
}
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"]:hover { background: #161F36; border-color: rgba(99, 102, 241, .65); transform: translateY(-1px); }
[class*="st-key-quiz_choice_"] [data-testid="stRadioOption"]:has(input:checked) {
  background: rgba(99, 102, 241, .18); border-color: var(--indigo); box-shadow: 0 0 0 1px rgba(99, 102, 241, .50);
}
[data-testid="stBaseButton-primary"]:focus-visible,
[data-testid="stBaseButton-secondary"]:focus-visible,
[data-testid="stButtonGroup"] button:focus-visible,
[data-testid="stTextInputField"]:focus-visible { outline: 2px solid var(--indigo) !important; outline-offset: 2px !important; }
.oa-mono, .oa-pill, .oa-eyebrow, .oa-kpi-label, .oa-q-num, .oa-keycap, .oa-progress-head, .oa-inline-code {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
}
.oa-inline-code { background: rgba(99, 102, 241, .16); color: #C7D2FE; padding: 1px 6px; border-radius: 5px; font-size: .88em; }
.oa-hero { background: linear-gradient(135deg, rgba(17, 24, 39, .96) 0%, rgba(22, 31, 51, .92) 100%); border: 1px solid var(--border); border-radius: 16px; padding: 22px 26px; margin-bottom: 18px; position: relative; overflow: hidden; box-shadow: 0 16px 36px rgba(2, 6, 23, .45); }
.oa-hero::before { content: ""; position: absolute; inset: 0 0 auto 0; height: 2px; background: linear-gradient(90deg, var(--indigo), var(--mint), transparent); }
.oa-hero-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.oa-eyebrow { font-size: .72rem; font-weight: 600; letter-spacing: .10em; text-transform: uppercase; color: #A5B4FC; margin-bottom: 6px; }
.oa-hero-title { font-size: 1.70rem; font-weight: 800; letter-spacing: -.025em; color: #F8FAFC; margin: 0 0 6px 0; line-height: 1.2; }
.oa-hero-sub { font-size: .94rem; color: var(--muted); margin: 0; max-width: 780px; line-height: 1.5; }
.oa-pill-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.oa-pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px; font-size: .73rem; font-weight: 600; white-space: nowrap; }
.oa-kpi-card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease; }
.oa-kpi-card:hover { transform: translateY(-2px); border-color: var(--indigo); box-shadow: 0 12px 26px rgba(99, 102, 241, .16); }
.oa-kpi-label { font-size: .72rem; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin-bottom: 6px; }
.oa-kpi-value { font-size: 1.55rem; font-weight: 800; color: #F8FAFC; letter-spacing: -.02em; line-height: 1.15; }
.oa-kpi-hint { font-size: .79rem; color: var(--muted); margin-top: 5px; }
.oa-card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 20px 22px; margin-bottom: 14px; transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease; }
.oa-card:hover { transform: translateY(-2px); border-color: rgba(99, 102, 241, .60); box-shadow: 0 12px 28px rgba(2, 6, 23, .45); }
.oa-q-header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.oa-q-num { font-size: .75rem; font-weight: 700; color: #A5B4FC; background: rgba(99, 102, 241, .14); border: 1px solid rgba(99, 102, 241, .35); border-radius: 8px; padding: 4px 10px; }
.oa-q-text { font-size: 1.02rem; font-weight: 600; color: #F8FAFC; line-height: 1.55; margin-bottom: 12px; }
.oa-opt-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 10px; }
.oa-opt-item { display: flex; align-items: flex-start; gap: 12px; background: #0E1525; border: 1px solid rgba(255, 255, 255, .10); border-radius: 10px; padding: 12px 14px; font-size: .90rem; color: #E5E7EB; line-height: 1.45; }
.oa-opt-item.is-correct { background: rgba(16, 185, 129, .14); border-color: rgba(16, 185, 129, .60); color: #ECFDF5; }
.oa-opt-item.is-wrong { background: rgba(244, 63, 94, .14); border-color: rgba(244, 63, 94, .60); color: #FFF1F2; }
.oa-keycap { font-size: .75rem; font-weight: 700; width: 26px; min-width: 26px; height: 26px; display: inline-flex; align-items: center; justify-content: center; border-radius: 7px; background: rgba(99, 102, 241, .16); border: 1px solid rgba(99, 102, 241, .35); color: #C7D2FE; flex-shrink: 0; }
.oa-explanation { margin-top: 14px; padding: 12px 14px; border-radius: 10px; background: rgba(99, 102, 241, .09); border-left: 3px solid var(--indigo); font-size: .89rem; color: #CBD5E1; line-height: 1.5; }
.oa-alert { border-radius: 12px; padding: 14px 18px; margin-bottom: 14px; border: 1px solid var(--border); }
.oa-alert-title { font-weight: 700; font-size: .92rem; margin-bottom: 4px; }
.oa-alert-body { font-size: .86rem; color: #CBD5E1; line-height: 1.45; }
.oa-progress-wrap { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; margin-bottom: 14px; }
.oa-progress-head { display: flex; justify-content: space-between; font-size: .78rem; color: #CBD5E1; margin-bottom: 8px; }
.oa-progress-track { width: 100%; height: 8px; background: var(--bg); border-radius: 999px; overflow: hidden; border: 1px solid rgba(255, 255, 255, .06); }
.oa-progress-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--indigo) 0%, var(--mint) 100%); transition: width .35s ease; }
.oa-ring-card { display: flex; align-items: center; gap: 18px; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; }
.oa-sidebar-brand { padding: 14px; border-radius: 14px; background: linear-gradient(145deg, rgba(99, 102, 241, .18), rgba(17, 24, 39, .95)); border: 1px solid rgba(99, 102, 241, .35); margin-bottom: 14px; }
.oa-mini-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 10px 0 12px 0; }
.oa-mini-card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 10px 6px; text-align: center; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: .01ms !important; animation-duration: .01ms !important; } }
</style>
""".strip()


def _compact_html(raw: str) -> str:
    """Dedent, strip blank lines, and left-align HTML for single-call st.markdown."""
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


def render_hero(
    title: str = "QuizForge AI",
    subtitle: str = "Faculty & Student Assessment Studio — structured MCQs with Pydantic v2 validation.",
    eyebrow: str = "OBSIDIAN ACADEMIC",
    pills_html: str = "",
) -> str:
    """Return an editorial hero banner with optional right-aligned status pills."""
    pills_block = f'<div class="oa-pill-row">{pills_html}</div>' if pills_html else ""
    return _compact_html(
        f"""
        <div class="oa-hero">
          <div class="oa-hero-top">
            <div>
              <div class="oa-eyebrow">{html.escape(eyebrow)}</div>
              <h1 class="oa-hero-title">{html.escape(title)}</h1>
              <p class="oa-hero-sub">{_format_rich_text(subtitle)}</p>
            </div>
            {pills_block}
          </div>
        </div>
        """
    )


def render_kpi_card(
    label: str,
    value: str,
    hint: str = "",
    accent: str = "indigo",
) -> str:
    """Return a Bento KPI card with top accent stripe and optional hint."""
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
    """Return a bordered question card with flex monospace A/B/C/D option badges."""
    question_text = str(_q_field(q, "question_text"))
    correct_opt = str(_q_field(q, "correct_option")).strip().upper()
    explanation = str(_q_field(q, "explanation") or "")

    diff_kind = "valid" if difficulty == "Easy" else "warn"
    badges = render_status_pill(difficulty, kind=diff_kind)
    if show_answer:
        badges += " " + render_status_pill(f"Answer: {correct_opt}", kind="valid")

    options_html = ""
    if show_options:
        opt_rows: list[str] = []
        for letter in ("A", "B", "C", "D"):
            opt_val = _q_field(q, f"option_{letter.lower()}")
            is_key = show_answer and letter == correct_opt
            cls = "oa-opt-item is-correct" if is_key else "oa-opt-item"
            opt_rows.append(
                f'<div class="{cls}"><span class="oa-keycap">{letter}</span>'
                f"<span>{_format_rich_text(opt_val)}</span></div>"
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
) -> str:
    """Return a graded question review card highlighting chosen vs correct options."""
    question_text = str(_q_field(q, "question_text"))
    explanation = str(_q_field(q, "explanation") or "")
    norm_chosen = chosen.strip().upper() if isinstance(chosen, str) and chosen.strip() else None
    norm_correct = correct_option.strip().upper()

    is_unanswered = norm_chosen is None
    is_correct = (not is_unanswered) and (norm_chosen == norm_correct)

    if is_correct:
        status_pill = render_status_pill("CORRECT", kind="valid")
        accent = "#10B981"
    elif is_unanswered:
        status_pill = render_status_pill("UNANSWERED", kind="warn")
        accent = "#F59E0B"
    else:
        status_pill = render_status_pill("INCORRECT", kind="error")
        accent = "#F43F5E"

    chosen_label = f"Chosen: {norm_chosen}" if norm_chosen else "Chosen: Unanswered"
    pills = (
        status_pill
        + " "
        + render_status_pill(chosen_label, kind="info")
        + " "
        + render_status_pill(f"Correct: {norm_correct}", kind="valid")
    )

    opt_rows: list[str] = []
    for letter in ("A", "B", "C", "D"):
        opt_val = _q_field(q, f"option_{letter.lower()}")
        extra_cls = ""
        if letter == norm_correct:
            extra_cls = " is-correct"
        elif letter == norm_chosen and not is_correct:
            extra_cls = " is-wrong"
        opt_rows.append(
            f'<div class="oa-opt-item{extra_cls}"><span class="oa-keycap">{letter}</span>'
            f"<span>{_format_rich_text(opt_val)}</span></div>"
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
          <svg width="96" height="96" viewBox="0 0 96 96" style="flex-shrink:0;" aria-label="Score ring">
            <circle cx="48" cy="48" r="{radius}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="8" />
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


def render_sidebar_brand() -> str:
    """Return the readable QuizForge AI sidebar brand card."""
    return _compact_html(
        """
        <div class="oa-sidebar-brand">
          <div class="oa-eyebrow" style="margin-bottom:4px;">OBSIDIAN ACADEMIC</div>
          <div style="font-size:1.22rem;font-weight:800;color:#F8FAFC;letter-spacing:-0.02em;">QuizForge AI</div>
          <div style="font-size:0.80rem;color:#94A3B8;margin-top:2px;">Faculty &amp; Student Assessment Studio</div>
        </div>
        """
    )


def render_sidebar_counters(quizzes: int, questions: int, attempts: int) -> str:
    """Return three compact SQLite row counters for the Control Center sidebar."""
    return _compact_html(
        f"""
        <div class="oa-mini-grid">
          <div class="oa-mini-card">
            <div class="oa-mono" style="font-size:1.05rem;font-weight:700;color:#F8FAFC;">{quizzes}</div>
            <div style="font-size:0.68rem;color:#94A3B8;text-transform:uppercase;">Quizzes</div>
          </div>
          <div class="oa-mini-card">
            <div class="oa-mono" style="font-size:1.05rem;font-weight:700;color:#F8FAFC;">{questions}</div>
            <div style="font-size:0.68rem;color:#94A3B8;text-transform:uppercase;">Questions</div>
          </div>
          <div class="oa-mini-card">
            <div class="oa-mono" style="font-size:1.05rem;font-weight:700;color:#F8FAFC;">{attempts}</div>
            <div style="font-size:0.68rem;color:#94A3B8;text-transform:uppercase;">Attempts</div>
          </div>
        </div>
        """
    )
