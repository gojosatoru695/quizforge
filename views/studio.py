"""Workspace 1 — Faculty Quiz Studio (Generate, Validate, Inspect & Export)."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
import streamlit as st

import config
import db
from llm_service import GenerationResult, QuizGenerationError, generate_quiz
from schemas import QuizPayload, QuizRequest, friendly_errors
from styles import (
    render_alert,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_question_card,
    render_status_pill,
)

STUDIO_PRESETS: dict[str, str] = {
    "Python Basics": "Functions, Scope & Lists",
    "SQL Fundamentals": "Joins, GROUP BY & ACID",
    "Data Structures": "Trees, Heaps & Hash Tables",
    "Operating Systems": "Processes, Deadlocks & Virtual Memory",
    "LLM Fundamentals": "Attention, RAG & Structured Output",
}


def _apply_studio_preset() -> None:
    """Fill Studio Subject and Topic when a quick-fill preset pill is picked."""
    picked = st.session_state.get("studio_preset_pills")
    if picked and picked in STUDIO_PRESETS:
        st.session_state["subject"] = picked
        st.session_state["topic"] = STUDIO_PRESETS[picked]
        st.session_state["studio_error"] = None


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "quiz"


def _keep_valid_difficulty() -> None:
    """Prevent segmented_control from deselecting difficulty to None."""
    if st.session_state.get("difficulty") is None:
        st.session_state["difficulty"] = st.session_state.get("_prev_difficulty", "Easy")
    else:
        st.session_state["_prev_difficulty"] = st.session_state["difficulty"]


def _launch_quiz_in_arena(quiz_id: int) -> None:
    """Switch cleanly into Student Arena with the newly generated quiz preloaded."""
    answers_store = st.session_state.setdefault("answers", {})
    answers_store[quiz_id] = {}
    for key in [k for k in st.session_state.keys() if str(k).startswith(f"arena_radio_{quiz_id}_")]:
        del st.session_state[key]
    st.session_state["active_quiz_id"] = quiz_id
    st.session_state["arena_quiz_selector"] = quiz_id
    st.session_state["arena_loaded_quiz_id"] = quiz_id
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex
    st.session_state["workspace"] = "Student Arena"
    st.session_state["_prev_workspace"] = "Student Arena"


def _effective_force_mock() -> bool:
    """Determine whether Mock Mode is forced by missing key or sidebar toggle."""
    if not config.has_live_llm():
        return True
    return bool(st.session_state.get("use_mock_mode", False))


def _run_generation(req: QuizRequest, *, force_mock: bool) -> None:
    """Execute quiz generation, persist to SQLite, and store result in session state."""
    st.session_state["studio_error"] = None
    try:
        with st.spinner("Synthesizing conceptual MCQs & validating Pydantic v2 contract..."):
            result = generate_quiz(req, force_mock=force_mock)
            quiz_id = db.save_quiz(result.payload, result)
        st.session_state["studio_result"] = result
        st.session_state["studio_quiz_id"] = quiz_id
        st.rerun()
    except QuizGenerationError as exc:
        st.session_state["studio_error"] = {
            "user_message": exc.user_message,
            "detail": config.redact_secret(exc.detail),
            "request": req.model_dump(),
        }
    except (sqlite3.Error, ValueError) as exc:
        st.session_state["studio_error"] = {
            "user_message": "Database persistence failed after quiz generation.",
            "detail": config.redact_secret(str(exc)),
            "request": req.model_dump(),
        }
    except Exception as exc:  # pragma: no cover - defensive fallback
        st.session_state["studio_error"] = {
            "user_message": "Unexpected error while generating the assessment.",
            "detail": config.redact_secret(str(exc)),
            "request": req.model_dump(),
        }


def _switch_to_mock_and_retry() -> None:
    """Flip sidebar Mock Mode toggle before widget instantiation and queue retry."""
    st.session_state["use_mock_mode"] = True
    st.session_state["sidebar_live_toggle"] = False
    studio_err = st.session_state.get("studio_error")
    if studio_err and "request" in studio_err:
        st.session_state["_pending_mock_retry"] = studio_err["request"]
        st.session_state["studio_error"] = None


def _render_empty_state() -> None:
    """Render a designed onboarding state before the first quiz generation."""
    with st.container(border=True):
        st.markdown(
            render_alert(
                "info",
                "Studio Ready — Design Your First Assessment",
                "Pick a quick-fill subject preset above or enter any university subject and topic to generate a schema-validated MCQ quiz.",
            ),
            unsafe_allow_html=True,
        )
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card(
                        "Step 01 · Configure",
                        "5–10 MCQs",
                        hint="Easy recall or Medium scenario tracing",
                        accent="indigo",
                    ),
                    render_kpi_card(
                        "Step 02 · Validate",
                        "Pydantic v2",
                        hint="Strict JSON contract + automatic retry",
                        accent="mint",
                    ),
                    render_kpi_card(
                        "Step 03 · Launch",
                        "SQLite Sync",
                        hint="Saved to `quiz_app.db` & ready for students",
                        accent="amber",
                    ),
                ]
            ),
            unsafe_allow_html=True,
        )


def render() -> None:
    """Render Workspace 1 (Generate Studio)."""
    pending_retry = st.session_state.pop("_pending_mock_retry", None)
    if pending_retry is not None:
        try:
            retry_req = QuizRequest.model_validate(pending_retry)
            _run_generation(retry_req, force_mock=True)
        except ValidationError as exc:
            st.session_state["studio_error"] = {
                "user_message": "Retry parameters failed validation.",
                "detail": " • ".join(friendly_errors(exc)),
                "request": pending_retry,
            }

    force_mock = _effective_force_mock()
    mode_pill = (
        render_status_pill("MOCK MODE", kind="mock")
        if force_mock
        else render_status_pill("LIVE LLM", kind="live")
    )
    valid_pill = render_status_pill("PYDANTIC v2 CONTRACT", kind="valid")

    st.markdown(
        render_page_header(
            title="Faculty Quiz Studio",
            subtitle="Generate schema-validated undergraduate MCQs saved directly to SQLite.",
            eyebrow="GENERATE STUDIO",
            pills_html=f"{mode_pill} {valid_pill}",
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("difficulty") is None:
        st.session_state["difficulty"] = st.session_state.get("_prev_difficulty", "Easy")

    with st.container(border=True):
        st.pills(
            "Quick-Fill Subject Presets",
            options=list(STUDIO_PRESETS.keys()),
            selection_mode="single",
            key="studio_preset_pills",
            on_change=_apply_studio_preset,
        )
        col_left, col_right = st.columns([1.35, 1.0], gap="large")
        with col_left:
            subject = st.text_input(
                "Subject",
                key="subject",
                placeholder="e.g., Python Basics, Operating Systems, Quantum Computing",
            )
            topic = st.text_input(
                "Topic / Lecture Module",
                key="topic",
                placeholder="e.g., Processes, Deadlocks & Virtual Memory",
            )
        with col_right:
            difficulty = st.segmented_control(
                "Difficulty",
                options=["Easy", "Medium"],
                key="difficulty",
                on_change=_keep_valid_difficulty,
            )
            num_questions = st.slider(
                "Number of Questions",
                min_value=5,
                max_value=10,
                key="num_questions",
            )
            st.caption("Strict contract: 2–60 char subject, 2–100 char topic, 5–10 MCQs.")

        generate_clicked = st.button(
            "Generate Structured Quiz",
            type="primary",
            key="generate_btn",
            width="stretch",
        )

    validation_errors: list[str] = []
    if generate_clicked:
        active_diff = difficulty or st.session_state.get("_prev_difficulty", "Easy")
        try:
            req = QuizRequest(
                subject=subject,
                topic=topic,
                difficulty=active_diff,  # type: ignore[arg-type]
                num_questions=int(num_questions),
            )
            _run_generation(req, force_mock=force_mock)
        except ValidationError as exc:
            st.session_state["studio_error"] = None
            validation_errors = friendly_errors(exc)

    if validation_errors:
        st.markdown(
            render_alert(
                "error",
                "Invalid Quiz Parameters",
                " • ".join(validation_errors),
            ),
            unsafe_allow_html=True,
        )

    studio_error: dict[str, Any] | None = st.session_state.get("studio_error")
    if studio_error:
        detail_msg = studio_error.get("detail") or "Please retry or switch to Mock Mode."
        st.markdown(
            render_alert("error", str(studio_error["user_message"]), str(detail_msg)),
            unsafe_allow_html=True,
        )
        st.button(
            "Switch to Mock Mode and retry",
            key="switch_mock_retry_btn",
            width="stretch",
            on_click=_switch_to_mock_and_retry,
        )

    result: GenerationResult | None = st.session_state.get("studio_result")
    quiz_id: int | None = st.session_state.get("studio_quiz_id")

    if result is None or quiz_id is None:
        if not validation_errors and not studio_error:
            _render_empty_state()
        return

    st.markdown("### Generated Assessment Preview")

    res_mode_pill = (
        render_status_pill("MOCK MODE", kind="mock")
        if result.mode == "MOCK_MODE"
        else render_status_pill("LIVE LLM", kind="live")
    )
    res_valid_pill = render_status_pill("Pydantic v2 Validated ✓", kind="valid")
    res_latency_pill = render_status_pill(f"{result.latency_ms:.1f} ms", kind="info")
    res_saved_pill = render_status_pill(f"Saved · Quiz #{quiz_id}", kind="live")
    st.markdown(
        f'<div class="oa-pill-row" style="margin-bottom:12px;">'
        f"{res_mode_pill} {res_valid_pill} {res_latency_pill} {res_saved_pill}</div>",
        unsafe_allow_html=True,
    )

    if result.notice:
        st.markdown(
            render_alert("info", "Engine Notice", result.notice),
            unsafe_allow_html=True,
        )

    act_c1, act_c2 = st.columns([1.2, 1.0], gap="medium")
    with act_c1:
        st.button(
            "Launch This Quiz →",
            type="primary",
            key="launch_quiz_btn",
            width="stretch",
            on_click=_launch_quiz_in_arena,
            args=(int(quiz_id),),
        )
    with act_c2:
        st.download_button(
            "Export JSON",
            data=result.payload.model_dump_json(indent=2),
            file_name=f"quiz_{quiz_id}_{_slugify(result.payload.subject)}.json",
            mime="application/json",
            key="export_json_btn",
            width="stretch",
        )

    show_answer = st.toggle(
        "Faculty Answer Key",
        value=False,
        key="faculty_answer_key",
    )

    with st.expander("Pydantic JSON & Validation Inspector", expanded=False):
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Status", result.validation_status, accent="mint"),
                    render_kpi_card("Attempts", str(result.attempts), hint=f"Model: `{result.model_used}`", accent="indigo"),
                    render_kpi_card("Repaired", "Yes" if result.repaired else "No", accent="amber" if result.repaired else "slate"),
                ]
            ),
            unsafe_allow_html=True,
        )
        st.markdown("**Validated Quiz JSON (`QuizPayload`)**")
        st.code(result.raw_json, language="json")
        st.markdown("**`QuizPayload` Pydantic JSON Schema**")
        st.code(json.dumps(QuizPayload.model_json_schema(), indent=2), language="json")

    total_q = len(result.payload.questions)
    for idx, question in enumerate(result.payload.questions, start=1):
        st.markdown(
            render_question_card(
                idx,
                total_q,
                question,
                result.payload.difficulty,
                show_answer=show_answer,
            ),
            unsafe_allow_html=True,
        )
