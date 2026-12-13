"""Feature 5 Student Workspaces — Explicit Adaptive Practice Compass & Daily 5 Spaced Review."""

from __future__ import annotations

import html
import sqlite3
import time
from typing import Any

import streamlit as st

import config
import db
from schemas import AdaptiveSessionRequest, HintResult, friendly_errors
from pydantic import ValidationError
import scoring
from services.adaptive_service import (
    answer_daily5_review_item,
    build_concept_mastery_path,
    evaluate_adaptive_stopping,
    list_eligible_adaptive_questions,
    select_next_adaptive_question,
    update_concept_mastery_estimate,
)
from services.hint_service import generate_hint_for_rung
from styles import (
    render_alert,
    render_hint_card,
    render_kpi_card,
    render_kpi_grid,
    render_page_header,
    render_progress_bar,
    render_question_card,
    render_review_card,
    render_status_pill,
)


def _get_student_adaptive_state(student_name: str) -> dict[str, Any]:
    by_student: dict[str, dict[str, Any]] = st.session_state.setdefault("adaptive_runner_by_student", {})
    return by_student.setdefault(
        student_name,
        {
            "active_session_id": None,
            "current_pick": None,
            "seen_question_ids": [],
            "seen_stems": [],
            "concepts_history": [],
            "opened_hints": {},
            "hint_open": False,
            "question_started_at": None,
            "last_feedback": None,
            "summary_session": None,
        },
    )


def _reset_adaptive_state(student_name: str) -> None:
    by_student: dict[str, dict[str, Any]] = st.session_state.setdefault("adaptive_runner_by_student", {})
    by_student[student_name] = {
        "active_session_id": None,
        "current_pick": None,
        "seen_question_ids": [],
        "seen_stems": [],
        "concepts_history": [],
        "opened_hints": {},
        "hint_open": False,
        "question_started_at": None,
        "last_feedback": None,
        "summary_session": None,
    }


def _finish_adaptive_session(student_name: str, *, ended_early: bool) -> None:
    state = _get_student_adaptive_state(student_name)
    sid = state.get("active_session_id")
    if sid is not None:
        done_sess = db.complete_adaptive_session(int(sid), ended_early=ended_early)
        state["summary_session"] = done_sess
    state["active_session_id"] = None
    state["current_pick"] = None


def render_adaptive_practice(
    student_name: str,
    *,
    on_open_daily5: Any = None,
    on_open_discover: Any = None,
) -> None:
    """Explicit opt-in Student Adaptive Practice workspace (separate from fixed quizzes)."""
    st.markdown(
        render_page_header(
            title="Adaptive Practice",
            subtitle=(
                "Guided practice selecting your weakest concepts and challenge fit using published, faculty-approved questions."
            ),
            eyebrow="ADAPTIVE COMPASS",
            pills_html=(
                render_status_pill(f"Student: {student_name}", kind="valid")
                + " "
                + render_status_pill("PRACTICE HEURISTIC · NOT CALIBRATED IRT", kind="info")
            ),
        ),
        unsafe_allow_html=True,
    )

    state = _get_student_adaptive_state(student_name)

    # Check if we just finished a session -> render clear summary + Mastery Paths
    if state.get("summary_session") is not None and state.get("active_session_id") is None:
        _render_adaptive_summary(
            student_name,
            state["summary_session"],
            on_open_daily5=on_open_daily5,
        )
        return

    active_sid = state.get("active_session_id")
    if active_sid is None:
        _render_adaptive_setup(
            student_name,
            state,
            on_open_discover=on_open_discover,
        )
        return

    sess = db.get_adaptive_session(int(active_sid))
    if sess is None or state.get("current_pick") is None:
        _reset_adaptive_state(student_name)
        st.rerun()
        return

    _render_active_adaptive_step(
        student_name,
        sess,
        state,
        on_open_daily5=on_open_daily5,
    )


def _render_adaptive_setup(
    student_name: str,
    state: dict[str, Any],
    *,
    on_open_discover: Any = None,
) -> None:
    st.markdown(
        render_alert(
            "info",
            "Transparent Learning Heuristic (Non-Clinical Practice Mode)",
            "Adaptive Practice uses a simple Elo/Rasch-inspired estimate (`0.05–0.95` band) shaped by correctness, "
            "confidence, and hints. It guides practice without overwriting fixed quiz behavior or claiming formal psychometric calibration.",
        ),
        unsafe_allow_html=True,
    )

    all_approved = [
        r
        for r in db.get_question_bank()
        if str(r.get("review_status") or "") == "approved"
        and str(r.get("workflow_status") or "") in ("published", "bank")
        and not bool(r.get("is_retired"))
    ]
    if not all_approved:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "warn",
                    "No Published Approved Questions Yet",
                    "Faculty must publish or approve questions before Adaptive Practice can select items.",
                ),
                unsafe_allow_html=True,
            )
            if on_open_discover is not None:
                st.button(
                    "Back to Discover Quizzes",
                    key="adapt_empty_disc_btn",
                    on_click=on_open_discover,
                )
        return

    subj_opts = sorted({str(r["subject"]) for r in all_approved})
    pre_subj = st.session_state.pop("adaptive_preselect_subject", None)
    if pre_subj in subj_opts:
        st.session_state["adapt_setup_subject"] = pre_subj
    elif st.session_state.get("adapt_setup_subject") not in subj_opts:
        st.session_state["adapt_setup_subject"] = subj_opts[0]

    with st.container(border=True):
        st.markdown("### Configure Adaptive Session")
        c1, c2 = st.columns([1.0, 1.3], gap="medium")
        with c1:
            chosen_subj = st.selectbox("Subject / Course", options=subj_opts, key="adapt_setup_subject")
        with c2:
            subj_pool = list_eligible_adaptive_questions(subject=chosen_subj)
            concept_opts = sorted({str(r.get("concept") or r["topic"]) for r in subj_pool})
            pre_cons = st.session_state.pop("adaptive_preselect_concepts", None)
            if isinstance(pre_cons, list):
                valid_pre = [c for c in pre_cons if c in concept_opts]
                if valid_pre:
                    st.session_state["adapt_setup_concepts"] = valid_pre
            chosen_concepts = st.multiselect(
                "Concepts Filter (leave empty for all concepts)",
                options=concept_opts,
                key="adapt_setup_concepts",
            )

        eligible_preview = list_eligible_adaptive_questions(
            subject=chosen_subj,
            concepts=chosen_concepts,
        )
        max_avail = len(eligible_preview)

        l1, l2 = st.columns([1.2, 1.0], gap="medium", vertical_alignment="bottom")
        with l1:
            len_choice = st.segmented_control(
                "Target Session Length",
                options=[5, 10, 15],
                default=5,
                format_func=lambda n: f"{n} Qs",
                key="adapt_setup_len",
            )
            target_len = int(len_choice or 5)
        with l2:
            hints_on = st.toggle(
                "Enable Progressive 3-Rung Hints",
                value=True,
                key="adapt_setup_hints",
            )

        st.caption(
            f"Eligible published & faculty-approved pool matching filter: **{max_avail} question(s)**. "
            + (
                f"(Session stops cleanly once all {max_avail} unseen questions are finished.)"
                if max_avail < target_len
                else f"Ready for full {target_len}-question run."
            )
        )

        if st.button(
            "Start Adaptive Session →",
            key="adapt_start_btn",
            type="primary",
            width="stretch",
            disabled=(max_avail == 0),
        ):
            try:
                req = AdaptiveSessionRequest(
                    student_name=student_name,
                    subject=chosen_subj,
                    concepts=list(chosen_concepts),
                    target_length=target_len,
                    hints_enabled=bool(hints_on),
                )
            except ValidationError as exc:
                st.markdown(
                    render_alert("error", "Invalid Configuration", " • ".join(friendly_errors(exc))),
                    unsafe_allow_html=True,
                )
                return

            sid = db.create_adaptive_session(
                student_name=req.student_name,
                subject=req.subject,
                concepts=req.concepts,
                target_length=req.target_length,
                hints_enabled=req.hints_enabled,
            )
            pick = select_next_adaptive_question(
                student_name=req.student_name,
                subject=req.subject,
                concepts=req.concepts,
            )
            if pick is None:
                st.markdown(
                    render_alert("warn", "No Eligible Questions", "No published approved items match your filter."),
                    unsafe_allow_html=True,
                )
                return

            state["active_session_id"] = sid
            state["current_pick"] = pick
            state["seen_question_ids"] = []
            state["seen_stems"] = []
            state["concepts_history"] = []
            state["opened_hints"] = {}
            state["hint_open"] = False
            state["question_started_at"] = time.monotonic()
            state["last_feedback"] = None
            state["summary_session"] = None
            st.rerun()


def _render_active_adaptive_step(
    student_name: str,
    sess: dict[str, Any],
    state: dict[str, Any],
    *,
    on_open_daily5: Any = None,
) -> None:
    _ = on_open_daily5
    sid = int(sess["session_id"])
    subject = str(sess["subject"])
    concepts_filter = list(sess.get("concepts") or [])
    target_len = int(sess["target_length"])
    hints_enabled = bool(sess.get("hints_enabled", True))
    answered_cnt = int(sess.get("answered_count") or 0)
    pick = dict(state["current_pick"])
    question = dict(pick["question"])
    qid = int(question["question_id"])

    if state.get("question_started_at") is None:
        state["question_started_at"] = time.monotonic()

    practiced_unique = list(dict.fromkeys(state.get("concepts_history") or []))
    practiced_str = ", ".join(practiced_unique[:4]) if practiced_unique else "Starting now"

    # Compact Adaptive Compass HUD (bands only — never claim false precision!)
    st.markdown("#### Adaptive Compass")
    st.markdown(
        render_kpi_grid(
            [
                render_kpi_card("Concept Focus", str(pick["concept"]), accent="indigo"),
                render_kpi_card(
                    "Mastery Band",
                    str(pick["mastery_band"]),
                    hint="Elo/Rasch practice heuristic",
                    accent="live" if pick["mastery_band"] in ("Proficient", "Strong") else "amber",
                ),
                render_kpi_card(
                    "Session Progress",
                    f"{answered_cnt} / {target_len}",
                    hint=f"{max(0, target_len - answered_cnt)} remaining",
                    accent="mint",
                ),
                render_kpi_card(
                    "Topics Practised",
                    str(len(practiced_unique)),
                    hint=practiced_str,
                    accent="slate",
                ),
            ],
            cols=4,
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_progress_bar(answered_cnt, target_len, label="Adaptive Session Progress"),
        unsafe_allow_html=True,
    )
    st.markdown(
        render_alert(
            "info",
            "Next-Question Rationale",
            str(pick["selection_reason"]),
        ),
        unsafe_allow_html=True,
    )

    if state.get("last_feedback"):
        fb = dict(state["last_feedback"])
        st.markdown(
            render_alert(
                "valid" if fb["is_correct"] else "warn",
                f"Previous Item: {'Correct' if fb['is_correct'] else 'Needs Review'} ({fb['concept']})",
                f"{fb['explanation']} · Band now: **{fb['mastery_band']}** ({fb['delta']:+.3f} shift)",
            ),
            unsafe_allow_html=True,
        )

    remaining_pool = list_eligible_adaptive_questions(
        subject=subject,
        concepts=concepts_filter,
        exclude_question_ids=set(state.get("seen_question_ids") or []) | {qid},
    )
    stop_eval = evaluate_adaptive_stopping(
        sess,
        available_remaining_count=len(remaining_pool) + 1,
    )
    if stop_eval.get("suggest_early_stop"):
        with st.container(border=True):
            es1, es2 = st.columns([2.0, 0.9], vertical_alignment="center")
            with es1:
                st.caption(str(stop_eval["early_stop_message"]))
            with es2:
                if st.button("End Early & Review", key=f"adapt_early_end_{sid}_{qid}", width="stretch"):
                    _finish_adaptive_session(student_name, ended_early=True)
                    st.rerun()

    st.markdown(
        render_question_card(
            answered_cnt + 1,
            target_len,
            question,
            str(question["difficulty"]),
            show_answer=False,
            show_options=False,
        ),
        unsafe_allow_html=True,
    )

    opt_key = f"adapt_radio_{sid}_{qid}"
    with st.container(key=f"adapt_choice_{sid}_{qid}"):
        chosen_opt = st.radio(
            label=f"Adaptive item {qid} options",
            options=["A", "B", "C", "D"],
            index=None,
            format_func=lambda opt: f"{opt}.  {question[f'option_{opt.lower()}']}",
            key=opt_key,
            label_visibility="collapsed",
        )

    conf_key = f"adapt_conf_{sid}_{qid}"
    if hints_enabled:
        c_conf, c_hint = st.columns([1.15, 1.0], gap="medium", vertical_alignment="bottom")
    else:
        c_conf = st.container()
        c_hint = None

    with c_conf:
        chosen_conf_lbl = st.pills(
            "Confidence (Optional)",
            options=["Guess", "Sure", "Certain"],
            selection_mode="single",
            key=conf_key,
        )
    conf_val = chosen_conf_lbl.lower() if chosen_conf_lbl in ("Guess", "Sure", "Certain") else None

    opened_hints: dict[int, dict[str, Any]] = state.setdefault("opened_hints", {})
    max_rung = max([rk for rk, h in opened_hints.items() if h.get("validation_status") != "unavailable"], default=0)
    weights = scoring.get_credit_schedule("standard")["weights"]

    if hints_enabled and c_hint is not None:
        with c_hint:
            if st.button(
                "Hide hints" if state.get("hint_open") else f"Need a hint? (Rungs 1–3 · max {weights[max_rung]:.2f}×)",
                key=f"adapt_hint_tog_{sid}_{qid}",
                width="stretch",
            ):
                state["hint_open"] = not bool(state.get("hint_open"))
                st.rerun()

        if state.get("hint_open"):
            with st.container(border=True):
                h1, h2, h3 = st.columns(3, gap="small")
                for r_num, lbl, col in (
                    (1, f"Rung 1 · Concept ({weights[1]:.2f}×)", h1),
                    (2, f"Rung 2 · Passage ({weights[2]:.2f}×)", h2),
                    (3, f"Rung 3 · Eliminate ({weights[3]:.2f}×)", h3),
                ):
                    with col:
                        already = r_num in opened_hints
                        if st.button(
                            lbl if not already else f"Rung {r_num} Opened ✓",
                            key=f"adapt_r{r_num}_{sid}_{qid}",
                            disabled=already,
                            width="stretch",
                        ):
                            prior = [
                                HintResult.model_validate(h)
                                for rk, h in sorted(opened_hints.items())
                                if int(rk) < r_num
                            ]
                            res_h = generate_hint_for_rung(
                                question,
                                rung=r_num,
                                subject=subject,
                                topic=str(question["topic"]),
                                prior_rungs=prior,
                                force_mock=(not config.has_live_llm() or bool(st.session_state.get("use_mock_mode", False))),
                            )
                            opened_hints[r_num] = res_h.model_dump()
                            st.rerun()
                for r_num in (1, 2, 3):
                    if r_num in opened_hints:
                        hd = opened_hints[r_num]
                        st.markdown(
                            render_hint_card(
                                hd,
                                credit_weight=weights[r_num] if hd.get("validation_status") != "unavailable" else None,
                            ),
                            unsafe_allow_html=True,
                        )

    if state.pop("_missing_choice_warn", False):
        st.markdown(
            render_alert("warn", "Select an Option", "Choose A, B, C, or D before submitting this adaptive step."),
            unsafe_allow_html=True,
        )

    b1, b2 = st.columns([1.5, 0.9], gap="medium")
    with b1:
        if st.button("Submit Answer & Continue →", key=f"adapt_next_{sid}_{qid}", type="primary", width="stretch"):
            if chosen_opt not in ("A", "B", "C", "D"):
                state["_missing_choice_warn"] = True
                st.rerun()

            elapsed_s = max(0.5, time.monotonic() - float(state.get("question_started_at") or time.monotonic()))
            corr_opt = str(question["correct_option"]).strip().upper()
            is_corr = chosen_opt == corr_opt

            upd = update_concept_mastery_estimate(
                student_name=student_name,
                subject=subject,
                concept=str(pick["concept"]),
                is_correct=is_corr,
                confidence=conf_val,
                hint_level=max_rung,
                time_seconds=elapsed_s,
                item_challenge=float(pick["item_challenge"]),
                credit_preset="standard",
            )
            db.record_adaptive_step(
                session_id=sid,
                step_number=answered_cnt + 1,
                question_id=qid,
                concept=str(pick["concept"]),
                selection_reason=str(pick["selection_reason"]),
                selected_option=str(chosen_opt),
                is_correct=is_corr,
                confidence=conf_val,
                hint_level=max_rung,
                awarded_credit=float(upd["awarded_credit"]),
                time_seconds=elapsed_s,
                theta_before=float(upd["theta_before"]),
                theta_after=float(upd["theta_after"]),
            )

            seen_qids = list(state.get("seen_question_ids") or [])
            seen_qids.append(qid)
            seen_stems = list(state.get("seen_stems") or [])
            seen_stems.append(str(question["question_text"]))
            con_hist = list(state.get("concepts_history") or [])
            con_hist.append(str(pick["concept"]))

            state["seen_question_ids"] = seen_qids
            state["seen_stems"] = seen_stems
            state["concepts_history"] = con_hist
            state["last_feedback"] = {
                "is_correct": is_corr,
                "concept": str(pick["concept"]),
                "explanation": str(question["explanation"]),
                "mastery_band": upd["mastery_band"],
                "delta": upd["delta"],
            }
            state["opened_hints"] = {}
            state["hint_open"] = False
            state["question_started_at"] = None

            updated_sess = db.get_adaptive_session(sid) or sess
            next_pool = list_eligible_adaptive_questions(
                subject=subject,
                concepts=concepts_filter,
                exclude_question_ids=set(seen_qids),
            )
            post_stop = evaluate_adaptive_stopping(
                updated_sess,
                available_remaining_count=len(next_pool),
            )
            if post_stop["must_stop"]:
                _finish_adaptive_session(student_name, ended_early=False)
                st.rerun()

            next_pick = select_next_adaptive_question(
                student_name=student_name,
                subject=subject,
                concepts=concepts_filter,
                seen_question_ids=seen_qids,
                seen_stems=seen_stems,
                session_concepts_history=con_hist,
            )
            if next_pick is None:
                _finish_adaptive_session(student_name, ended_early=False)
                st.rerun()
            state["current_pick"] = next_pick
            state["question_started_at"] = time.monotonic()
            st.rerun()

    with b2:
        if st.button("End Session Now", key=f"adapt_stop_{sid}_{qid}", width="stretch"):
            _finish_adaptive_session(student_name, ended_early=True)
            st.rerun()


def _render_adaptive_summary(
    student_name: str,
    session_data: dict[str, Any],
    *,
    on_open_daily5: Any = None,
) -> None:
    ans_n = int(session_data.get("answered_count") or 0)
    raw_ok = int(session_data.get("raw_correct_count") or 0)
    adj_pts = float(session_data.get("hint_adjusted_sum") or 0.0)
    raw_pct = round((raw_ok / ans_n) * 100.0, 1) if ans_n else 0.0
    adj_pct = round((adj_pts / ans_n) * 100.0, 1) if ans_n else 0.0
    subj = str(session_data.get("subject") or "")

    st.markdown(
        render_alert(
            "valid",
            f"Adaptive Practice Summary ({str(session_data.get('status') or 'completed').replace('_', ' ').title()})",
            f"Completed **{ans_n}** question(s) in **{subj}**. Raw accuracy: **{raw_ok}/{ans_n} ({raw_pct:.1f}%)** · "
            f"Hint-Adjusted Credit: **{adj_pts:.2f}/{ans_n} ({adj_pct:.1f}%)**.",
        ),
        unsafe_allow_html=True,
    )

    items = list(session_data.get("items") or [])
    mastery_map = db.get_student_mastery_map(student_name, subject=subj)
    practiced_concepts = sorted({str(it["concept"]) for it in items})
    weak_concepts = [
        c
        for c in practiced_concepts
        if any(not bool(it["is_correct"]) and str(it["concept"]) == c for it in items)
        or (mastery_map.get((subj, c)) and float(mastery_map[(subj, c)]["ability_estimate"]) < 0.65)
    ]

    if practiced_concepts:
        st.markdown("### Concept Mastery Bands (Updated Practice Heuristic)")
        cols = st.columns(min(4, max(1, len(practiced_concepts))), gap="medium")
        for idx, c_lbl in enumerate(practiced_concepts[:4]):
            m = mastery_map.get((subj, c_lbl)) or {}
            band = str(m.get("mastery_band") or "Building Baseline")
            raw_c = int(m.get("raw_correct_count") or 0)
            raw_t = int(m.get("raw_attempt_count") or 0)
            with cols[idx % len(cols)]:
                st.markdown(
                    render_kpi_card(
                        c_lbl[:28],
                        band,
                        hint=f"Raw {raw_c}/{raw_t} · Credit {float(m.get('hint_adjusted_credit_sum') or 0):.2f}",
                        accent="mint" if band in ("Proficient", "Strong") else "amber",
                    ),
                    unsafe_allow_html=True,
                )

    if weak_concepts:
        st.divider()
        st.markdown("### Mastery Path & Scheduled Daily 5 Follow-Ups")
        for w_con in weak_concepts[:3]:
            path = build_concept_mastery_path(
                student_name=student_name,
                subject=subj,
                concept=w_con,
                auto_schedule_daily5=True,
            )
            with st.container(border=True):
                st.markdown(f"**Weak Concept Focus: `{subj} — {w_con}`**")
                if path["micro_lesson"]:
                    ml = path["micro_lesson"]
                    st.markdown(
                        f"**Course Brain Micro-Lesson** (`Chunk #{ml['chunk_id']}` · {ml['original_filename']} · {ml['source_locator']}):"
                    )
                    st.caption(ml["excerpt"])
                else:
                    st.caption("No Course Brain notes indexed for this concept yet — use the official explanations below.")
                st.caption(
                    f"Scheduled **{len(path['scheduled_review_ids'])}** approved review item(s) into your **Daily 5** queue."
                )

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        if st.button("Start Another Adaptive Session", key="adapt_summary_new_btn", type="primary", width="stretch"):
            _reset_adaptive_state(student_name)
            st.rerun()
    with c2:
        if on_open_daily5 is not None:
            st.button(
                "Open Daily 5 Review Queue →",
                key="adapt_summary_daily5_btn",
                width="stretch",
                on_click=on_open_daily5,
            )

    if items:
        st.divider()
        st.markdown("#### Step-by-Step Session Review")
        for it in items:
            q_view = {
                "question_id": it["question_id"],
                "question_text": it["question_text"],
                "option_a": it["option_a"],
                "option_b": it["option_b"],
                "option_c": it["option_c"],
                "option_d": it["option_d"],
                "correct_option": it["correct_option"],
                "explanation": it["explanation"],
                "hint_level": it["hint_level"],
                "confidence": it["confidence"],
                "time_seconds": it["time_seconds"],
                "awarded_credit": it["awarded_credit"],
            }
            st.caption(f"Step {it['step_number']} · Concept: **{it['concept']}** · {it['selection_reason']}")
            st.markdown(
                render_review_card(
                    int(it["step_number"]),
                    q_view,
                    it["selected_option"],
                    str(it["correct_option"]),
                    show_personal_signals=True,
                ),
                unsafe_allow_html=True,
            )


def render_daily5(
    student_name: str,
    *,
    on_open_adaptive: Any = None,
) -> None:
    """Student Daily 5 spaced-review workspace (strictly shows genuinely due scheduled items)."""
    st.markdown(
        render_page_header(
            title="Daily 5 Review",
            subtitle=f"Up to five due spaced-repetition questions tailored to {student_name}'s weak concepts.",
            eyebrow="SPACED REVIEW QUEUE",
            pills_html=render_status_pill(f"Student: {student_name}", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    due_items = db.get_due_daily5_items(student_name, limit=5, include_upcoming=False)
    upcoming_items = db.get_due_daily5_items(student_name, limit=10, include_upcoming=True)
    future_only = [u for u in upcoming_items if u["schedule_id"] not in {d["schedule_id"] for d in due_items}]

    if not due_items:
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "info",
                    "No Scheduled Reviews Due Right Now",
                    f"{student_name} has **0 due review questions** at this timestamp. QuizForge AI never invents "
                    "synthetic due tasks—complete an **Adaptive Practice** session or review a missed concept to populate your spaced queue.",
                ),
                unsafe_allow_html=True,
            )
            if on_open_adaptive is not None:
                st.button(
                    "Launch Adaptive Practice →",
                    key="daily5_empty_adapt_btn",
                    type="primary",
                    on_click=on_open_adaptive,
                )
    else:
        st.caption(f"Showing **{len(due_items)} due** spaced-review question(s) (max 5 per session).")
        d5_feedback: dict[int, dict[str, Any]] = st.session_state.setdefault("daily5_feedback_cache", {})
        for idx, item in enumerate(due_items, start=1):
            sched_id = int(item["schedule_id"])
            qid = int(item["question_id"])
            with st.container(border=True):
                st.markdown(
                    f'<div class="oa-pill-row" style="margin-bottom:6px;">'
                    f'{render_status_pill(f"Due #{idx}", kind="warn")} '
                    f'{render_status_pill(f"{item['subject']} · {item['concept']}", kind="info")} '
                    f'{render_status_pill(f"Interval: {float(item['interval_days']):.1f}d", kind="slate")}'
                    f"</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    render_question_card(
                        idx,
                        len(due_items),
                        item,
                        str(item["difficulty"]),
                        show_answer=False,
                        show_options=False,
                    ),
                    unsafe_allow_html=True,
                )
                r_key = f"d5_radio_{student_name}_{sched_id}_{qid}"
                c_key = f"d5_conf_{student_name}_{sched_id}_{qid}"
                ans = st.radio(
                    f"Daily 5 Q{idx}",
                    options=["A", "B", "C", "D"],
                    index=None,
                    format_func=lambda o: f"{o}.  {item[f'option_{o.lower()}']}",
                    key=r_key,
                    label_visibility="collapsed",
                )
                conf_lbl = st.pills(
                    "Confidence (Optional)",
                    options=["Guess", "Sure", "Certain"],
                    selection_mode="single",
                    key=c_key,
                )
                if st.button(
                    "Submit Review Answer",
                    key=f"d5_sub_{student_name}_{sched_id}_{qid}",
                    type="primary",
                ):
                    if ans not in ("A", "B", "C", "D"):
                        st.warning("Select A, B, C, or D first.")
                    else:
                        out = answer_daily5_review_item(
                            student_name=student_name,
                            review_item=item,
                            selected_option=str(ans),
                            confidence=conf_lbl.lower() if conf_lbl else None,
                        )
                        d5_feedback[sched_id] = out
                        st.rerun()

                if sched_id in d5_feedback:
                    res = d5_feedback[sched_id]
                    st.markdown(
                        render_alert(
                            "valid" if res["is_correct"] else "warn",
                            "Correct — Interval Extended!" if res["is_correct"] else "Kept Due for Reinforcement",
                            f"{res['explanation']}  \nNext scheduled interval: **{res['new_interval_days']:.1f} day(s)** · Mastery band: **{res['mastery_update']['mastery_band']}**",
                        ),
                        unsafe_allow_html=True,
                    )

    if future_only:
        st.divider()
        st.markdown("### Upcoming Scheduled Reviews")
        st.dataframe(
            [
                {
                    "subject": u["subject"],
                    "concept": u["concept"],
                    "question": str(u["question_text"])[:90],
                    "interval_days": float(u["interval_days"]),
                    "next_due": str(u.get("next_due_at_local") or u["next_due_at"]),
                    "status": u["status"],
                }
                for u in future_only
            ],
            width="stretch",
            hide_index=True,
        )
