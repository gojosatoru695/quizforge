"""Reusable Interactive Assessment Runner & Graded Review Engine.

Maintains student-isolated, quiz-isolated answers inside `st.session_state`
so answers never disappear when switching Focus Mode <-> Exam Sheet, never leak
across quizzes, and never leak across simulated student profiles.
"""

from __future__ import annotations

from collections.abc import Callable
import re
import sqlite3
import time
from typing import Any
from uuid import uuid4

import streamlit as st

import config
import db
from schemas import HintResult
import scoring
from services.hint_service import (
    ClockFn,
    create_timer_state,
    finalize_timers_on_submit,
    focus_question_timer,
    generate_hint_for_rung,
    pause_timer,
    snapshot_elapsed_times,
)
from services.adaptive_service import update_concept_mastery_estimate
from services.misconception_service import explain_mistake_with_rag
from styles import (
    render_alert,
    render_hint_card,
    render_kpi_card,
    render_kpi_grid,
    render_progress_bar,
    render_question_card,
    render_results_summary,
    render_review_card,
    render_status_pill,
)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def get_student_quiz_answers(student_name: str, quiz_id: int) -> dict[int, str | None]:
    """Return isolated in-session answer map for `(student_name, quiz_id)`."""
    root = st.session_state.setdefault("student_answers", {})
    by_student = root.setdefault(student_name, {})
    return by_student.setdefault(int(quiz_id), {})


def get_student_quiz_diagnostics(student_name: str, quiz_id: int) -> dict[str, Any]:
    """Return isolated in-session Hint Ladder, Confidence, and Timing state for `(student, quiz)`."""
    root = st.session_state.setdefault("student_diagnostics", {})
    by_student = root.setdefault(student_name, {})
    return by_student.setdefault(
        int(quiz_id),
        {
            "hints": {},
            "max_rung": {},
            "confidence": {},
            "hint_open": {},
            "evidence_meta": {},
            "timer": create_timer_state(),
        },
    )


def _get_clock() -> ClockFn:
    custom = st.session_state.get("_hint_clock")
    return custom if callable(custom) else time.monotonic


def pause_student_quiz_timers(student_name: str, quiz_id: int | None = None) -> None:
    """Pause active question timing cleanly whenever the student leaves the taking screen."""
    root = st.session_state.get("student_diagnostics") or {}
    by_student = root.get(student_name) or {}
    clk = _get_clock()
    if quiz_id is not None:
        entry = by_student.get(int(quiz_id))
        if isinstance(entry, dict) and isinstance(entry.get("timer"), dict):
            pause_timer(entry["timer"], clock=clk)
        return
    for entry in by_student.values():
        if isinstance(entry, dict) and isinstance(entry.get("timer"), dict):
            pause_timer(entry["timer"], clock=clk)


def clear_student_quiz_answers(student_name: str, quiz_id: int) -> None:
    """Clear only this `(student_name, quiz_id)` draft answers, diagnostics, and widget states."""
    root = st.session_state.setdefault("student_answers", {})
    by_student = root.setdefault(student_name, {})
    by_student[int(quiz_id)] = {}
    d_root = st.session_state.setdefault("student_diagnostics", {})
    d_by_student = d_root.setdefault(student_name, {})
    d_by_student[int(quiz_id)] = {
        "hints": {},
        "max_rung": {},
        "confidence": {},
        "hint_open": {},
        "evidence_meta": {},
        "timer": create_timer_state(),
    }
    slug = _slugify(student_name)
    prefixes = (
        f"arena_radio_{slug}_{int(quiz_id)}_",
        f"arena_conf_{slug}_{int(quiz_id)}_",
        f"arena_hint_tog_{slug}_{int(quiz_id)}_",
    )
    for key in [k for k in st.session_state.keys() if str(k).startswith(prefixes)]:
        del st.session_state[key]


def _keep_view_mode() -> None:
    if st.session_state.get("arena_view_mode") is None:
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )
    else:
        st.session_state["_prev_arena_view_mode"] = st.session_state["arena_view_mode"]


def _keep_review_filter() -> None:
    if st.session_state.get("arena_review_filter") is None:
        st.session_state["arena_review_filter"] = st.session_state.get(
            "_prev_arena_review_filter", "All questions"
        )
    else:
        st.session_state["_prev_arena_review_filter"] = st.session_state["arena_review_filter"]


def _record_answer(student_name: str, quiz_id: int, question_id: int, radio_key: str) -> None:
    choice = st.session_state.get(radio_key)
    quiz_answers = get_student_quiz_answers(student_name, quiz_id)
    if choice in ("A", "B", "C", "D"):
        quiz_answers[int(question_id)] = choice
        st.session_state["arena_confirm_unanswered"] = False


def _record_confidence(student_name: str, quiz_id: int, question_id: int, conf_key: str) -> None:
    raw = st.session_state.get(conf_key)
    diag = get_student_quiz_diagnostics(student_name, quiz_id)
    conf_map: dict[int, str | None] = diag.setdefault("confidence", {})
    if isinstance(raw, str) and raw.strip().lower() in ("guess", "sure", "certain"):
        conf_map[int(question_id)] = raw.strip().lower()
    else:
        conf_map[int(question_id)] = None


def _toggle_hint_drawer(student_name: str, quiz_id: int, question_id: int) -> None:
    diag = get_student_quiz_diagnostics(student_name, quiz_id)
    open_map: dict[int, bool] = diag.setdefault("hint_open", {})
    qid = int(question_id)
    open_map[qid] = not bool(open_map.get(qid, False))


def _set_focus_index(index: int) -> None:
    st.session_state["arena_q_index"] = index


def _ensure_view_mode_key() -> None:
    if not st.session_state.get("arena_view_mode"):
        st.session_state["arena_view_mode"] = st.session_state.get(
            "_prev_arena_view_mode", "Focus Mode"
        )


def _render_question_radio(
    student_name: str,
    quiz_id: int,
    question: dict[str, Any],
    order_num: int,
    total: int,
    difficulty: str,
    *,
    quiz_subject: str = "",
    quiz_topic: str = "",
    hints_enabled: bool = True,
    credit_preset: str = "standard",
) -> None:
    """Render question card, option radios, optional confidence signal, and compact Hint Ladder."""
    qid = int(question["question_id"])
    st.markdown(
        render_question_card(
            order_num,
            total,
            question,
            difficulty,
            show_answer=False,
            show_options=False,
        ),
        unsafe_allow_html=True,
    )

    options = ["A", "B", "C", "D"]
    quiz_answers = get_student_quiz_answers(student_name, quiz_id)
    saved_choice = quiz_answers.get(qid)
    selected_idx = options.index(saved_choice) if saved_choice in options else None
    slug = _slugify(student_name)
    radio_key = f"arena_radio_{slug}_{quiz_id}_{qid}"

    with st.container(key=f"quiz_choice_{slug}_{quiz_id}_{qid}"):
        st.radio(
            label=f"Question {order_num} choices",
            options=options,
            index=selected_idx,
            format_func=lambda opt: f"{opt}.  {question[f'option_{opt.lower()}']}",
            key=radio_key,
            on_change=_record_answer,
            args=(student_name, quiz_id, qid, radio_key),
            label_visibility="collapsed",
        )

    diag = get_student_quiz_diagnostics(student_name, quiz_id)
    conf_map: dict[int, str | None] = diag.setdefault("confidence", {})
    saved_conf = conf_map.get(qid)
    saved_conf_lbl = saved_conf.title() if saved_conf in ("guess", "sure", "certain") else None
    conf_key = f"arena_conf_{slug}_{quiz_id}_{qid}"
    if conf_key not in st.session_state and saved_conf_lbl is not None:
        st.session_state[conf_key] = saved_conf_lbl

    schedule = scoring.get_credit_schedule(credit_preset)
    weights = schedule["weights"]

    if hints_enabled:
        c_conf, c_hint_btn = st.columns([1.15, 1.0], gap="medium", vertical_alignment="bottom")
    else:
        c_conf = st.container()
        c_hint_btn = None

    with c_conf:
        st.pills(
            "Confidence (Optional)",
            options=["Guess", "Sure", "Certain"],
            selection_mode="single",
            default=saved_conf_lbl,
            key=conf_key,
            on_change=_record_confidence,
            args=(student_name, quiz_id, qid, conf_key),
        )

    if hints_enabled and c_hint_btn is not None:
        hints_by_q: dict[int, dict[int, dict[str, Any]]] = diag.setdefault("hints", {})
        opened_rungs = hints_by_q.setdefault(qid, {})
        max_rung = int(diag.setdefault("max_rung", {}).get(qid, 0))
        is_open = bool(diag.setdefault("hint_open", {}).get(qid, False))
        summary_txt = (
            f"Need a hint? (Rung {max_rung} opened · max {weights[max_rung]:.2f} pts)"
            if max_rung > 0
            else f"Need a hint? (3 rungs · {weights[1]:.2f}/{weights[2]:.2f}/{weights[3]:.2f} pts)"
        )
        with c_hint_btn:
            st.button(
                "Hide hints" if is_open else summary_txt,
                key=f"arena_hint_tog_{slug}_{quiz_id}_{qid}",
                width="stretch",
                on_click=_toggle_hint_drawer,
                args=(student_name, quiz_id, qid),
            )

        if is_open:
            with st.container(border=True):
                st.caption(
                    f"Partial credit uses ONLY the highest rung opened (never stacked; wrong/blank = 0.00): "
                    f"Rung 1 → `{weights[1]:.2f}×` · Rung 2 → `{weights[2]:.2f}×` · Rung 3 → `{weights[3]:.2f}×`."
                )
                b1, b2, b3 = st.columns(3, gap="small")
                rung_specs = (
                    (1, f"Rung 1 · Concept ({weights[1]:.2f}×)", b1),
                    (2, f"Rung 2 · Passage ({weights[2]:.2f}×)", b2),
                    (3, f"Rung 3 · Eliminate ({weights[3]:.2f}×)", b3),
                )
                for r_num, btn_lbl, col_ctx in rung_specs:
                    with col_ctx:
                        already = r_num in opened_rungs
                        if st.button(
                            btn_lbl if not already else f"Rung {r_num} Opened ✓",
                            key=f"arena_hint_r{r_num}_{slug}_{quiz_id}_{qid}",
                            disabled=already,
                            width="stretch",
                        ):
                            prior = [
                                HintResult.model_validate(h)
                                for rk, h in sorted(opened_rungs.items())
                                if int(rk) < r_num
                            ]
                            force_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))
                            res_hint = generate_hint_for_rung(
                                question,
                                rung=r_num,
                                subject=quiz_subject,
                                topic=quiz_topic,
                                prior_rungs=prior,
                                force_mock=force_mock,
                            )
                            opened_rungs[r_num] = res_hint.model_dump()
                            if res_hint.validation_status != "unavailable":
                                cur_max = int(diag["max_rung"].get(qid, 0))
                                diag["max_rung"][qid] = max(cur_max, r_num)
                                if res_hint.source_chunk_ids:
                                    ev_meta = diag.setdefault("evidence_meta", {})
                                    ev_meta[qid] = {
                                        "chunk_id": res_hint.source_chunk_ids[0],
                                        "quote": res_hint.source_quote or res_hint.hint_text[:280],
                                        "locator": " · ".join(
                                            p for p in (res_hint.source_filename, res_hint.source_locator) if p
                                        ),
                                    }
                            st.rerun()

                for r_num in (1, 2, 3):
                    if r_num in opened_rungs:
                        h_dict = opened_rungs[r_num]
                        st.markdown(
                            render_hint_card(
                                h_dict,
                                credit_weight=weights[r_num] if h_dict.get("validation_status") != "unavailable" else None,
                            ),
                            unsafe_allow_html=True,
                        )


def submit_attempt_once(
    quiz_id: int,
    student_name: str,
    answers_map: dict[int, str | None],
    *,
    question_ids: list[int] | None = None,
) -> int | None:
    """Persist attempt + per-question diagnostics once per submission token."""
    completed_tokens: set[str] = st.session_state.setdefault("arena_completed_tokens", set())
    token = st.session_state.get("arena_submission_token") or uuid4().hex
    if token in completed_tokens or st.session_state.get("arena_submitted_attempt_id") is not None:
        return st.session_state.get("arena_submitted_attempt_id")

    diag = get_student_quiz_diagnostics(student_name, quiz_id)
    qids = question_ids or list(
        dict.fromkeys(
            list(answers_map.keys())
            + list((diag.get("max_rung") or {}).keys())
            + list((diag.get("confidence") or {}).keys())
        )
    )
    clk = _get_clock()
    elapsed_by_q = finalize_timers_on_submit(diag["timer"], qids, clock=clk)
    hints_map = diag.get("hints") or {}
    max_rung_map = diag.get("max_rung") or {}
    conf_map = diag.get("confidence") or {}
    ev_meta_map = diag.get("evidence_meta") or {}

    diag_payload: dict[int, dict[str, Any]] = {}
    for qid in qids:
        qid_i = int(qid)
        ev_info = ev_meta_map.get(qid_i) or {}
        if not ev_info and qid_i in hints_map and hints_map[qid_i]:
            # Fall back to highest opened grounded hint citation
            for rk in sorted(hints_map[qid_i].keys(), reverse=True):
                hd = hints_map[qid_i][rk]
                if hd.get("source_chunk_ids"):
                    ev_info = {
                        "chunk_id": hd["source_chunk_ids"][0],
                        "quote": hd.get("source_quote") or hd.get("hint_text", "")[:280],
                        "locator": " · ".join(
                            p for p in (hd.get("source_filename", ""), hd.get("source_locator", "")) if p
                        ),
                    }
                    break
        diag_payload[qid_i] = {
            "confidence": conf_map.get(qid_i),
            "time_seconds": float(elapsed_by_q.get(qid_i, 0.0)),
            "hint_level": int(max_rung_map.get(qid_i, 0)),
            "evidence_chunk_id": ev_info.get("chunk_id"),
            "evidence_quote": str(ev_info.get("quote") or ""),
            "evidence_locator": str(ev_info.get("locator") or ""),
        }

    st.session_state["arena_submit_error"] = None
    try:
        attempt_id = db.save_attempt(
            quiz_id,
            student_name,
            answers_map,
            diagnostics=diag_payload,
        )
    except (ValueError, sqlite3.Error) as exc:
        st.session_state["arena_submit_error"] = f"Could not save attempt: {exc}"
        return None

    completed_tokens.add(token)
    st.session_state["arena_submitted_attempt_id"] = attempt_id
    st.session_state["arena_confirm_unanswered"] = False
    clear_student_quiz_answers(student_name, quiz_id)

    # Non-blocking update to Feature 5 Concept Mastery & Daily 5 schedule for weak responses
    try:
        saved_details = db.get_attempt_details(attempt_id)
        if saved_details:
            subj = str(saved_details["subject"])
            preset = str(saved_details.get("credit_preset") or "standard")
            for pq in saved_details.get("per_question") or []:
                if pq.get("is_unanswered"):
                    continue
                q_id = int(pq["question_id"])
                concept_lbl = str(pq.get("concept") or saved_details.get("topic") or subj)
                is_c = bool(pq.get("is_correct"))
                upd = update_concept_mastery_estimate(
                    student_name=student_name,
                    subject=subj,
                    concept=concept_lbl,
                    is_correct=is_c,
                    confidence=pq.get("confidence"),
                    hint_level=int(pq.get("hint_level") or 0),
                    time_seconds=pq.get("time_seconds"),
                    item_challenge=0.55 if saved_details.get("difficulty") == "Medium" else 0.35,
                    credit_preset=preset,
                )
                if not is_c or float(upd["theta_after"]) < 0.55:
                    db.schedule_review_item(
                        student_name=student_name,
                        question_id=q_id,
                        subject=subj,
                        concept=concept_lbl,
                        due_offset_days=0.0 if not is_c else 1.0,
                        interval_days=1.0,
                        status="due" if not is_c else "pending",
                    )
    except Exception:
        pass
    return attempt_id


def render_attempt_results(
    attempt_id: int,
    *,
    show_actions: bool = True,
    on_retake: Callable[[], None] | None = None,
    on_back_dashboard: Callable[[], None] | None = None,
    on_choose_quiz: Callable[[], None] | None = None,
    filter_key: str = "arena_review_filter",
) -> None:
    """Render complete graded results visualization and question-by-question review."""
    try:
        details = db.get_attempt_details(attempt_id)
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Read Error", f"Could not load Attempt #{attempt_id}: {exc}"),
            unsafe_allow_html=True,
        )
        return

    if details is None:
        st.markdown(
            render_alert("error", "Attempt Not Found", f"Attempt #{attempt_id} could not be loaded."),
            unsafe_allow_html=True,
        )
        return

    tier = str(details["tier"])
    tier_kind = "valid" if tier == "Mastery" else ("live" if tier == "Proficient" else "warn")
    has_diag = bool(details.get("has_diagnostics"))

    st.markdown(
        f"### {details['score']} / {details['total_questions']} correct · Raw Score ({details['percentage']:.1f}%)"
    )
    if has_diag:
        adj_pts = float(details.get("hint_adjusted_score") or 0.0)
        adj_pct = float(details.get("hint_adjusted_percentage") or 0.0)
        preset_lbl = str(details.get("credit_preset") or "standard")
        st.caption(
            f"**Hint-Adjusted Score:** {adj_pts:.2f} / {details['total_questions']} pts "
            f"({adj_pct:.1f}% · preset `{preset_lbl}`) — computed from highest rung opened per correct question."
        )

    rungs_bd = details.get("rungs_breakdown") or {}
    pills_str = (
        f'<div class="oa-pill-row" style="margin-bottom:12px;">'
        f"{render_status_pill(tier, kind=tier_kind)} "
        f"{render_status_pill(details['quiz_code'], kind='live')} "
        f"{render_status_pill(f'Attempt #{attempt_id}', kind='info')} "
        f"{render_status_pill(str(details['student_name']), kind='info')}"
    )
    if has_diag:
        hints_q_cnt = int(details.get("hints_opened_questions", 0))
        hints_lbl = f"Hints Used: {hints_q_cnt} Q(s)"
        rungs_lbl = f"R1:{rungs_bd.get(1,0)} R2:{rungs_bd.get(2,0)} R3:{rungs_bd.get(3,0)}"
        pills_str += (
            f" {render_status_pill(hints_lbl, kind='warn' if hints_q_cnt else 'valid')}"
            f" {render_status_pill(rungs_lbl, kind='info')}"
        )
    pills_str += "</div>"
    st.markdown(pills_str, unsafe_allow_html=True)

    kpi_cards = [
        render_kpi_card("Raw Score", f"{details['score']}/{details['total_questions']}", hint=f"{details['percentage']:.1f}%", accent="indigo"),
        render_kpi_card("Correct", str(details["correct"]), accent="mint"),
        render_kpi_card("Incorrect", str(details["incorrect"]), accent="rose"),
        render_kpi_card("Unanswered", str(details["unanswered"]), accent="amber"),
    ]
    if has_diag:
        kpi_cards.insert(
            1,
            render_kpi_card(
                "Hint-Adjusted Score",
                f"{float(details['hint_adjusted_score']):.2f}/{details['total_questions']}",
                hint=f"{float(details['hint_adjusted_percentage']):.1f}% ({details.get('credit_preset', 'standard')})",
                accent="live",
            ),
        )

    st.markdown(
        render_results_summary(
            details["percentage"],
            tier,
            kpi_cards,
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_progress_bar(
            details["correct"],
            details["total_questions"],
            label="Accuracy Score (Raw)",
        ),
        unsafe_allow_html=True,
    )
    if has_diag:
        st.markdown(
            render_alert(
                "info",
                "Formative Learning Signals (Non-Punitive)",
                "Hints, confidence checks, and focus timing are learning signals designed to guide revision—not a punitive ranking. Compare **Raw Score** alongside **Hint-Adjusted Score** to spot which ideas still need independent recall practice.",
            ),
            unsafe_allow_html=True,
        )

    md_report = scoring.build_review_markdown(details)
    if show_actions:
        r1_c1, r1_c2 = st.columns([1.25, 1.0], gap="medium")
        with r1_c1:
            st.download_button(
                "Download Review Report",
                data=md_report,
                file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
                mime="text/markdown",
                type="primary",
                key=f"{filter_key}_dl_md_btn",
                width="stretch",
            )
        with r1_c2:
            if on_back_dashboard is not None:
                st.button(
                    "Back to Student Dashboard",
                    key=f"{filter_key}_back_dash_btn",
                    width="stretch",
                    on_click=on_back_dashboard,
                )

        if on_retake is not None or on_choose_quiz is not None:
            r2_c1, r2_c2 = st.columns([1.25, 1.0], gap="medium")
            with r2_c1:
                if on_retake is not None:
                    st.button(
                        "Retake Quiz",
                        key=f"{filter_key}_retake_btn",
                        width="stretch",
                        on_click=on_retake,
                    )
            with r2_c2:
                if on_choose_quiz is not None:
                    st.button(
                        "Discover Other Quizzes",
                        key=f"{filter_key}_discover_btn",
                        width="stretch",
                        on_click=on_choose_quiz,
                    )
    else:
        st.download_button(
            "Download Review Report (.md)",
            data=md_report,
            file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            key=f"{filter_key}_single_dl_md_btn",
        )

    st.divider()
    st.markdown("#### Review Answers")

    prev_key = f"_prev_{filter_key}"
    if st.session_state.get(filter_key) is None:
        st.session_state[filter_key] = st.session_state.get(prev_key, "All questions")

    def _keep_local_filter() -> None:
        if st.session_state.get(filter_key) is None:
            st.session_state[filter_key] = st.session_state.get(prev_key, "All questions")
        else:
            st.session_state[prev_key] = st.session_state[filter_key]

    review_filter = st.segmented_control(
        "Filter Review",
        options=["All questions", "Incorrect only"],
        key=filter_key,
        on_change=_keep_local_filter,
    )
    active_filter = review_filter or st.session_state.get(prev_key, "All questions")

    items = list(details["per_question"])
    if active_filter == "Incorrect only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_alert(
                "valid",
                "Perfect Score — Zero Missed Questions",
                "Every question was answered correctly. Switch to 'All questions' to review explanations.",
            ),
            unsafe_allow_html=True,
        )
        return

    rag_cache: dict[str, dict[str, Any]] = st.session_state.setdefault("arena_mistake_rag", {})
    force_mock = not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))

    for item in items:
        st.markdown(
            render_review_card(
                item["question_number"],
                item,
                item["selected_option"],
                item["correct_option"],
                show_personal_signals=True,
            ),
            unsafe_allow_html=True,
        )
        if not item["is_correct"] and not item["is_unanswered"]:
            qid = int(item["question_id"])
            cache_key = f"{attempt_id}_{qid}"
            ec1, ec2 = st.columns([0.9, 2.2], vertical_alignment="center")
            with ec1:
                if st.button(
                    "Explain my mistake" if cache_key not in rag_cache else "Refresh Explanation",
                    key=f"{filter_key}_explain_btn_{attempt_id}_{qid}",
                    width="stretch",
                ):
                    res_rag = explain_mistake_with_rag(
                        item,
                        subject=str(details["subject"]),
                        topic=str(details["topic"]),
                        force_mock=force_mock,
                    )
                    rag_cache[cache_key] = res_rag.model_dump()
            if cache_key in rag_cache:
                rag_res = rag_cache[cache_key]
                with st.container(border=True):
                    is_grounded = rag_res.get("status") == "grounded"
                    mode_lbl = str(rag_res.get("mode") or "RULE-BASED-RAG")
                    st.markdown(
                        f"{render_status_pill('Grounded RAG Explanation' if is_grounded else 'Insufficient Course Notes', kind='valid' if is_grounded else 'warn')} "
                        f"{render_status_pill(mode_lbl, kind='live' if 'LIVE' in mode_lbl else 'info')}",
                        unsafe_allow_html=True,
                    )
                    st.markdown(str(rag_res.get("explanation") or ""))
                    cits = list(rag_res.get("citations") or [])
                    if cits:
                        for c in cits:
                            loc_str = f" ({c['source_locator']})" if c.get("source_locator") else ""
                            st.caption(
                                f"Cited: `Chunk #{c['chunk_id']}` · **{c['original_filename']}**{loc_str} — \"{c['quote']}\""
                            )
                    if rag_res.get("next_action"):
                        st.caption(f"Next Action: {rag_res['next_action']}")


def render_assessment_runner(
    quiz_data: dict[str, Any],
    student_name: str,
    *,
    on_submit_success: Callable[[int], None],
    on_back_to_instructions: Callable[[], None],
) -> None:
    """Render Focus Mode / Exam Sheet runner for an active quiz attempt."""
    selected_quiz_id = int(quiz_data["quiz_id"])
    questions: list[dict[str, Any]] = list(quiz_data["questions"])
    question_ids = [int(q["question_id"]) for q in questions]
    total_q = len(questions)
    quiz_answers = get_student_quiz_answers(student_name, selected_quiz_id)
    diag = get_student_quiz_diagnostics(student_name, selected_quiz_id)
    clk = _get_clock()

    hints_enabled = bool(quiz_data.get("hints_enabled", True))
    credit_preset = str(quiz_data.get("credit_preset") or "standard")

    answered_count = sum(
        1 for q in questions if quiz_answers.get(int(q["question_id"])) in ("A", "B", "C", "D")
    )

    if st.session_state.get("arena_submission_token") is None:
        st.session_state["arena_submission_token"] = uuid4().hex

    def _on_back_click() -> None:
        pause_timer(diag["timer"], clock=clk)
        on_back_to_instructions()

    with st.container(border=True):
        st.markdown(
            f"**{quiz_data['subject']}** — {quiz_data['topic']}  \n"
            f"Code: `{quiz_data['quiz_code']}` · Difficulty: `{quiz_data['difficulty']}` · "
            f"`{total_q}` Questions · Student: **{student_name}**"
        )
        top_mode, top_back = st.columns([1.5, 1.0], gap="medium", vertical_alignment="bottom")
        with top_mode:
            _ensure_view_mode_key()
            view_mode_raw = st.segmented_control(
                "View Mode",
                options=["Focus Mode", "Exam Sheet"],
                key="arena_view_mode",
                on_change=_keep_view_mode,
            )
        with top_back:
            st.button(
                "Back to Instructions",
                key="arena_back_instructions_btn",
                width="stretch",
                on_click=_on_back_click,
            )

    view_mode = view_mode_raw or st.session_state.get("_prev_arena_view_mode", "Focus Mode")

    st.markdown(
        render_progress_bar(
            answered_count,
            total_q,
            label=f"{answered_count} / {total_q} answered",
        ),
        unsafe_allow_html=True,
    )

    if view_mode == "Focus Mode":
        current_idx = max(0, min(int(st.session_state.get("arena_q_index", 0)), total_q - 1))
        st.session_state["arena_q_index"] = current_idx
        current_q = questions[current_idx]
        current_qid = int(current_q["question_id"])
        focus_question_timer(diag["timer"], current_qid, clock=clk)
        elapsed_snap = snapshot_elapsed_times(diag["timer"], clock=clk)

        for row_start in range(0, total_q, 5):
            row_end = min(total_q, row_start + 5)
            chip_cols = st.columns(row_end - row_start, gap="small")
            for col_idx, idx in enumerate(range(row_start, row_end)):
                qid = int(questions[idx]["question_id"])
                marker = "✓" if quiz_answers.get(qid) in ("A", "B", "C", "D") else "•"
                with chip_cols[col_idx]:
                    st.button(
                        f"{idx + 1} {marker}",
                        key=f"arena_jump_{selected_quiz_id}_{idx}",
                        type="primary" if idx == current_idx else "secondary",
                        width="stretch",
                        on_click=_set_focus_index,
                        args=(idx,),
                    )

        _render_question_radio(
            student_name,
            selected_quiz_id,
            current_q,
            current_idx + 1,
            total_q,
            str(quiz_data["difficulty"]),
            quiz_subject=str(quiz_data["subject"]),
            quiz_topic=str(quiz_data["topic"]),
            hints_enabled=hints_enabled,
            credit_preset=credit_preset,
        )

        p_col, m_col, n_col = st.columns([1.0, 1.2, 1.0], gap="medium")
        with p_col:
            st.button(
                "← Previous",
                key="arena_prev_btn",
                disabled=(current_idx == 0),
                width="stretch",
                on_click=_set_focus_index,
                args=(max(0, current_idx - 1),),
            )
        with m_col:
            active_s = elapsed_snap.get(current_qid, 0.0)
            st.markdown(
                f'<div class="oa-mono" style="text-align:center;color:#A5B4C8;padding-top:8px;">'
                f"Question {current_idx + 1} of {total_q} · Active {active_s:.0f}s</div>",
                unsafe_allow_html=True,
            )
        with n_col:
            st.button(
                "Next →",
                key="arena_next_btn",
                disabled=(current_idx >= total_q - 1),
                width="stretch",
                on_click=_set_focus_index,
                args=(min(total_q - 1, current_idx + 1),),
            )
    else:
        pause_timer(diag["timer"], clock=clk)
        st.caption(
            "Exam Sheet mode renders all questions together; active Focus Mode per-question timing pauses automatically in multi-question view (server-side rerun timing only)."
        )
        for idx, q in enumerate(questions, start=1):
            _render_question_radio(
                student_name,
                selected_quiz_id,
                q,
                idx,
                total_q,
                str(quiz_data["difficulty"]),
                quiz_subject=str(quiz_data["subject"]),
                quiz_topic=str(quiz_data["topic"]),
                hints_enabled=hints_enabled,
                credit_preset=credit_preset,
            )

    st.divider()

    if st.session_state.get("arena_confirm_unanswered"):
        unanswered_count = total_q - answered_count
        st.markdown(
            render_alert(
                "warn",
                "Confirm Partial Submission",
                f"{unanswered_count} unanswered — submit anyway or return to quiz?",
            ),
            unsafe_allow_html=True,
        )
        c_yes, c_keep = st.columns(2, gap="medium")
        with c_yes:
            if st.button(
                "Submit anyway",
                type="primary",
                key="arena_confirm_submit_btn",
                width="stretch",
            ):
                attempt_id = submit_attempt_once(
                    selected_quiz_id,
                    student_name,
                    quiz_answers,
                    question_ids=question_ids,
                )
                if attempt_id is not None:
                    on_submit_success(attempt_id)
                    st.rerun()
        with c_keep:
            if st.button(
                "Return to quiz",
                key="arena_keep_answering_btn",
                width="stretch",
            ):
                st.session_state["arena_confirm_unanswered"] = False
                st.rerun()
    else:
        if st.button(
            "Submit Assessment",
            type="primary",
            key="arena_submit_btn",
            width="stretch",
        ):
            if answered_count < total_q:
                st.session_state["arena_confirm_unanswered"] = True
                st.rerun()
            else:
                attempt_id = submit_attempt_once(
                    selected_quiz_id,
                    student_name,
                    quiz_answers,
                    question_ids=question_ids,
                )
                if attempt_id is not None:
                    on_submit_success(attempt_id)
                    st.rerun()

    submit_err = st.session_state.pop("arena_submit_error", None)
    if submit_err:
        st.markdown(
            render_alert("error", "Submission Error", str(submit_err)),
            unsafe_allow_html=True,
        )
