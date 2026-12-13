"""Workspace 3B — Faculty Create Quiz (AI Quiz Generator + Manual Quiz Builder)."""

from __future__ import annotations

import html
import json
import re
import sqlite3
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
import streamlit as st

import config
import db
import llm_service
from llm_service import GenerationResult, QuizGenerationError
from mock_bank import generate_mock_quiz
from schemas import MCQItem, QuizPayload, QuizRequest, friendly_errors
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
    "SQL Fundamentals": "Joins, Aggregates & Constraints",
    "Data Structures": "Heaps, Hashing & Graph Traversal",
    "Operating Systems": "Processes, Deadlocks & Virtual Memory",
    "LLM Fundamentals": "Attention, RAG & Structured Output",
}


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "quiz"


def _blank_question() -> dict[str, str]:
    return {
        "question_text": "",
        "option_a": "",
        "option_b": "",
        "option_c": "",
        "option_d": "",
        "correct_option": "A",
        "explanation": "",
    }


def ensure_faculty_draft() -> dict[str, Any]:
    """Return initialized editable faculty quiz draft in `st.session_state`."""
    if "faculty_draft" not in st.session_state:
        st.session_state["faculty_draft"] = {
            "subject": "Python Basics",
            "topic": "Functions, Scope & Lists",
            "description": "",
            "difficulty": "Easy",
            "questions": [],
            "source_mode": "AI",
            "gen_result": None,
            "published_quiz_id": None,
            "published_code": "",
            "rev": 1,
        }
    return st.session_state["faculty_draft"]


def add_question_to_draft(item: dict[str, Any] | None = None, *, switch_to_manual: bool = False) -> None:
    """Append a question dict (copy) into the active draft without mutating source data."""
    draft = ensure_faculty_draft()
    if len(draft["questions"]) >= 10:
        st.session_state["_builder_notice"] = ("warn", "Maximum 10 questions reached in current draft.")
        return
    src = item or _blank_question()
    draft["questions"].append(
        {
            "question_text": str(src.get("question_text", "")),
            "option_a": str(src.get("option_a", "")),
            "option_b": str(src.get("option_b", "")),
            "option_c": str(src.get("option_c", "")),
            "option_d": str(src.get("option_d", "")),
            "correct_option": str(src.get("correct_option", "A") or "A").strip().upper(),
            "explanation": str(src.get("explanation", "")),
        }
    )
    draft["published_quiz_id"] = None
    draft["published_code"] = ""
    draft["rev"] += 1
    if switch_to_manual:
        st.session_state["builder_mode"] = "Manual Quiz Builder"
        st.session_state["_prev_builder_mode"] = "Manual Quiz Builder"


def _bump_rev(draft: dict[str, Any]) -> None:
    draft["rev"] += 1
    draft["published_quiz_id"] = None
    draft["published_code"] = ""


def _sync_draft_fields_from_widgets(draft: dict[str, Any]) -> None:
    """Persist live edited question widget values back into the draft list."""
    rev = int(draft["rev"])
    for idx, q in enumerate(draft["questions"]):
        qt = st.session_state.get(f"draft_qt_{rev}_{idx}")
        if qt is not None:
            q["question_text"] = qt
        for letter in ("a", "b", "c", "d"):
            ov = st.session_state.get(f"draft_opt_{letter}_{rev}_{idx}")
            if ov is not None:
                q[f"option_{letter}"] = ov
        co = st.session_state.get(f"draft_corr_{rev}_{idx}")
        if co in ("A", "B", "C", "D"):
            q["correct_option"] = co
        ex = st.session_state.get(f"draft_exp_{rev}_{idx}")
        if ex is not None:
            q["explanation"] = ex
        curr_key = str(q.get("correct_option", "A")).upper()
        manual_misc: dict[str, dict[str, str]] = dict(q.get("_manual_misc") or {})
        for letter in ("A", "B", "C", "D"):
            if letter == curr_key:
                continue
            ml = st.session_state.get(f"draft_mlbl_{rev}_{idx}_{letter}")
            md = st.session_state.get(f"draft_mdsc_{rev}_{idx}_{letter}")
            mc = st.session_state.get(f"draft_mcor_{rev}_{idx}_{letter}")
            if ml is not None or md is not None or mc is not None:
                manual_misc[letter] = {
                    "label": str(ml or ""),
                    "description": str(md or ""),
                    "corrective_explanation": str(mc or ""),
                }
        q["_manual_misc"] = manual_misc


def _apply_studio_preset() -> None:
    picked = st.session_state.get("studio_preset_pills")
    if picked and picked in STUDIO_PRESETS:
        draft = ensure_faculty_draft()
        draft["subject"] = picked
        draft["topic"] = STUDIO_PRESETS[picked]
        st.session_state["subject"] = picked
        st.session_state["topic"] = STUDIO_PRESETS[picked]
        st.session_state["studio_error"] = None


def _keep_valid_difficulty() -> None:
    if st.session_state.get("difficulty") is None:
        st.session_state["difficulty"] = st.session_state.get("_prev_difficulty", "Easy")
    else:
        st.session_state["_prev_difficulty"] = st.session_state["difficulty"]


def _keep_builder_mode() -> None:
    if st.session_state.get("builder_mode") is None:
        st.session_state["builder_mode"] = st.session_state.get(
            "_prev_builder_mode", "AI Quiz Generator"
        )
    else:
        st.session_state["_prev_builder_mode"] = st.session_state["builder_mode"]


def _open_receipts_for_quiz(quiz_id: int) -> None:
    st.session_state["receipts_selected_quiz_id"] = int(quiz_id)
    st.session_state["_rcpt_apply_preselect"] = True
    st.session_state["builder_mode"] = "Receipts & Approval"
    st.session_state["_prev_builder_mode"] = "Receipts & Approval"


def _open_course_brain_from_builder() -> None:
    st.session_state["active_workspace"] = "Course Brain"
    st.session_state["workspace"] = "Course Brain"


def _effective_force_mock() -> bool:
    if not config.has_live_llm():
        return True
    return bool(st.session_state.get("use_mock_mode", False))


def _sync_inline_engine() -> None:
    chosen = st.session_state.get("builder_engine_radio")
    if chosen in ("Live LLM", "Mock Mode"):
        st.session_state["user_engine_pref"] = chosen
        st.session_state["use_mock_mode"] = chosen == "Mock Mode"
        st.session_state["sidebar_engine_mode"] = chosen
        st.session_state["studio_error"] = None


def _run_inline_connection_test() -> None:
    st.session_state["llm_connection_result"] = llm_service.test_llm_connection()
    st.session_state["llm_cfg_fingerprint"] = config.get_llm_config_fingerprint()


def _load_generation_into_draft(req: QuizRequest, *, force_mock: bool, description: str) -> None:
    """Generate AI/Mock questions cleanly into editable draft without premature publish."""
    st.session_state["studio_error"] = None
    try:
        with st.spinner("Generating structured MCQs & validating Pydantic v2 schema..."):
            result = llm_service.generate_quiz(req, force_mock=force_mock)
        draft = ensure_faculty_draft()
        draft["subject"] = result.payload.subject
        draft["topic"] = result.payload.topic
        draft["description"] = description.strip()
        draft["difficulty"] = result.payload.difficulty
        draft["questions"] = [q.model_dump() for q in result.payload.questions]
        draft["source_mode"] = "AI"
        draft["gen_result"] = result
        draft["published_quiz_id"] = None
        draft["published_code"] = ""
        draft["rev"] += 1
        st.session_state["studio_result"] = result
        st.rerun()
    except QuizGenerationError as exc:
        st.session_state["studio_error"] = {
            "user_message": exc.user_message,
            "detail": config.redact_secret(exc.detail),
            "request": req.model_dump(),
            "description": description,
        }
    except Exception as exc:  # pragma: no cover - defensive guard
        st.session_state["studio_error"] = {
            "user_message": "Unexpected error while generating draft questions.",
            "detail": config.redact_secret(str(exc)),
            "request": req.model_dump(),
            "description": description,
        }


def _switch_to_mock_and_retry() -> None:
    st.session_state["user_engine_pref"] = "Mock Mode"
    st.session_state["use_mock_mode"] = True
    st.session_state["sidebar_engine_mode"] = "Mock Mode"
    studio_err = st.session_state.get("studio_error")
    if studio_err and "request" in studio_err:
        st.session_state["_pending_mock_retry"] = studio_err["request"]
        st.session_state["_pending_mock_desc"] = studio_err.get("description", "")
        st.session_state["studio_error"] = None


def _open_student_preview(quiz_id: int) -> None:
    """Launch Student Portal directly to Assessment Instructions in preview mode."""
    st.session_state["faculty_preview_mode"] = True
    st.session_state["active_role"] = "student"
    st.session_state["active_workspace"] = "My Assessments"
    st.session_state["workspace"] = "My Assessments"
    st.session_state["student_active_quiz_id"] = int(quiz_id)
    st.session_state["active_quiz_id"] = int(quiz_id)
    st.session_state["student_stage"] = "instructions"
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_confirm_unanswered"] = False
    st.session_state["arena_submission_token"] = uuid4().hex


def _reset_new_draft() -> None:
    st.session_state.pop("faculty_draft", None)
    st.session_state["studio_result"] = None
    st.session_state["studio_error"] = None
    ensure_faculty_draft()


def _validate_single_item(raw_q: dict[str, Any]) -> tuple[bool, list[str]]:
    try:
        MCQItem.model_validate(raw_q)
        return True, []
    except ValidationError as exc:
        return False, friendly_errors(exc)


def _render_question_editor_and_preview(draft: dict[str, Any]) -> None:
    """Render question editing cards, preview toggle, Pydantic inspection, and Publish."""
    questions: list[dict[str, str]] = draft["questions"]
    _sync_draft_fields_from_widgets(draft)

    if draft.get("published_quiz_id") is not None:
        pub_id = int(draft["published_quiz_id"])
        pub_code = str(draft["published_code"] or db.format_quiz_code(pub_id))
        with st.container(border=True):
            st.markdown(
                render_alert(
                    "valid",
                    f"Assessment Published · {pub_code}",
                    f"Quiz #{pub_id} ({draft['subject']} — {draft['topic']}) is now live in the Student Portal catalog.",
                ),
                unsafe_allow_html=True,
            )
            st.markdown(
                f'Join Code: <span class="oa-code-chip">{html.escape(pub_code)}</span>',
                unsafe_allow_html=True,
            )
            pc1, pc2 = st.columns([1.2, 1.0], gap="medium")
            with pc1:
                st.button(
                    "Open Student Preview",
                    key="published_student_preview_btn",
                    type="primary",
                    width="stretch",
                    on_click=_open_student_preview,
                    args=(pub_id,),
                )
            with pc2:
                st.button(
                    "Create Another Quiz",
                    key="published_new_draft_btn",
                    width="stretch",
                    on_click=_reset_new_draft,
                )

    st.divider()

    # Header bar for Editor vs Student Preview + Add Question
    q_count = len(questions)
    count_kind = "valid" if 5 <= q_count <= 10 else "warn"
    st.markdown(
        f'<div class="oa-pill-row" style="margin-bottom:10px;">'
        f"{render_status_pill(f'{q_count} / 5–10 Questions', kind=count_kind)} "
        f"{render_status_pill('UNPUBLISHED DRAFT' if draft.get('published_quiz_id') is None else 'PUBLISHED', kind='info')}</div>",
        unsafe_allow_html=True,
    )

    h1, h2, h3 = st.columns([1.3, 1.0, 1.0], gap="medium", vertical_alignment="bottom")
    with h1:
        preview_mode = st.toggle(
            "Student Preview Mode",
            value=False,
            key="builder_preview_toggle",
        )
    with h2:
        if st.button(
            "+ Add Question",
            key="draft_add_question_btn",
            disabled=(q_count >= 10),
            width="stretch",
        ):
            add_question_to_draft()
            st.rerun()
    with h3:
        if st.button(
            "Import 5 Mock Questions",
            key="draft_import_sample_btn",
            width="stretch",
        ):
            try:
                sample_req = QuizRequest(
                    subject=draft["subject"] or "Python Basics",
                    topic=draft["topic"] or "Core Concepts",
                    difficulty=draft["difficulty"] if draft["difficulty"] in ("Easy", "Medium") else "Easy",
                    num_questions=5,
                )
                sample_payload, _ = generate_mock_quiz(sample_req, seed=42)
                draft["questions"] = [q.model_dump() for q in sample_payload.questions]
                _bump_rev(draft)
                st.rerun()
            except ValidationError as exc:
                st.session_state["_builder_notice"] = ("error", " • ".join(friendly_errors(exc)))

    if q_count == 0:
        st.markdown(
            render_alert(
                "info",
                "Empty Assessment Draft",
                "Click **+ Add Question** above to author questions manually, copy questions from **Question Bank**, or click **Import 5 Mock Questions**.",
            ),
            unsafe_allow_html=True,
        )
        return

    if preview_mode:
        st.markdown("### Quiz Preview (Student View)")
        st.markdown(
            render_kpi_grid(
                [
                    render_kpi_card("Subject", str(draft["subject"]), accent="indigo"),
                    render_kpi_card("Topic", str(draft["topic"]), accent="slate"),
                    render_kpi_card("Difficulty", str(draft["difficulty"]), accent="amber"),
                    render_kpi_card("Questions", str(q_count), accent="mint"),
                ],
                cols=4,
            ),
            unsafe_allow_html=True,
        )
        if draft.get("description"):
            st.caption(f"Description: {draft['description']}")
        for idx, q in enumerate(questions, start=1):
            st.markdown(
                render_question_card(
                    idx,
                    q_count,
                    q,
                    str(draft["difficulty"]),
                    show_answer=False,
                    show_options=True,
                ),
                unsafe_allow_html=True,
            )
    else:
        st.markdown("### Question Editor")
        rev = int(draft["rev"])
        for idx, q in enumerate(questions):
            is_valid, item_errs = _validate_single_item(q)
            badge = (
                render_status_pill("Valid ✓", kind="valid")
                if is_valid
                else render_status_pill("Needs Fix", kind="warn")
            )
            with st.container(border=True):
                st.markdown(
                    f'<div class="oa-q-header"><span class="oa-q-num">QUESTION {idx + 1:02d}</span>{badge}</div>',
                    unsafe_allow_html=True,
                )
                if not is_valid:
                    st.caption(" • ".join(item_errs))

                st.text_area(
                    "Question Text",
                    value=str(q.get("question_text", "")),
                    key=f"draft_qt_{rev}_{idx}",
                    height=82,
                    placeholder="Minimum 10 characters conceptual stem...",
                )
                oc1, oc2 = st.columns(2, gap="medium")
                with oc1:
                    st.text_input("Option A", value=str(q.get("option_a", "")), key=f"draft_opt_a_{rev}_{idx}")
                    st.text_input("Option C", value=str(q.get("option_c", "")), key=f"draft_opt_c_{rev}_{idx}")
                with oc2:
                    st.text_input("Option B", value=str(q.get("option_b", "")), key=f"draft_opt_b_{rev}_{idx}")
                    st.text_input("Option D", value=str(q.get("option_d", "")), key=f"draft_opt_d_{rev}_{idx}")

                ec1, ec2 = st.columns([0.75, 1.85], gap="medium")
                with ec1:
                    opts = ["A", "B", "C", "D"]
                    cur = str(q.get("correct_option", "A")).strip().upper()
                    if cur not in opts:
                        cur = "A"
                    st.selectbox(
                        "Correct Answer",
                        options=opts,
                        index=opts.index(cur),
                        key=f"draft_corr_{rev}_{idx}",
                    )
                with ec2:
                    st.text_input(
                        "Explanation (15–500 chars)",
                        value=str(q.get("explanation", "")),
                        key=f"draft_exp_{rev}_{idx}",
                    )

                with st.expander("Optional Distractor Misconceptions (Wrong Options)", expanded=False):
                    st.caption(
                        "Attach optional faculty misconception tags for wrong options (leave blank or `unclassified` when inapplicable)."
                    )
                    cur_corr_opt = str(q.get("correct_option", "A")).upper()
                    saved_m_map = dict(q.get("_manual_misc") or {})
                    for opt_l in ("A", "B", "C", "D"):
                        if opt_l == cur_corr_opt:
                            continue
                        cur_mm = saved_m_map.get(opt_l, {})
                        mm1, mm2, mm3 = st.columns([0.9, 1.1, 1.1])
                        with mm1:
                            st.text_input(
                                f"Opt {opt_l} Misconception Label",
                                value=str(cur_mm.get("label") or ""),
                                key=f"draft_mlbl_{rev}_{idx}_{opt_l}",
                                placeholder="unclassified",
                            )
                        with mm2:
                            st.text_input(
                                f"Opt {opt_l} Why Tempting",
                                value=str(cur_mm.get("description") or ""),
                                key=f"draft_mdsc_{rev}_{idx}_{opt_l}",
                            )
                        with mm3:
                            st.text_input(
                                f"Opt {opt_l} Correction",
                                value=str(cur_mm.get("corrective_explanation") or ""),
                                key=f"draft_mcor_{rev}_{idx}_{opt_l}",
                            )

                a1, a2, a3, a4 = st.columns(4, gap="small")
                with a1:
                    if st.button("Duplicate", key=f"draft_dup_{rev}_{idx}", disabled=(q_count >= 10), width="stretch"):
                        _sync_draft_fields_from_widgets(draft)
                        draft["questions"].insert(idx + 1, dict(draft["questions"][idx]))
                        _bump_rev(draft)
                        st.rerun()
                with a2:
                    if st.button("Move Up", key=f"draft_up_{rev}_{idx}", disabled=(idx == 0), width="stretch"):
                        _sync_draft_fields_from_widgets(draft)
                        qs_list = draft["questions"]
                        qs_list[idx - 1], qs_list[idx] = qs_list[idx], qs_list[idx - 1]
                        _bump_rev(draft)
                        st.rerun()
                with a3:
                    if st.button("Move Down", key=f"draft_dn_{rev}_{idx}", disabled=(idx >= q_count - 1), width="stretch"):
                        _sync_draft_fields_from_widgets(draft)
                        qs_list = draft["questions"]
                        qs_list[idx + 1], qs_list[idx] = qs_list[idx], qs_list[idx + 1]
                        _bump_rev(draft)
                        st.rerun()
                with a4:
                    if st.button("Delete", key=f"draft_del_{rev}_{idx}", width="stretch"):
                        _sync_draft_fields_from_widgets(draft)
                        draft["questions"].pop(idx)
                        _bump_rev(draft)
                        st.rerun()

    import scoring

    # Hint Ladder policy bar for Faculty publishing
    hp1, hp2 = st.columns([1.0, 1.4], gap="medium", vertical_alignment="center")
    with hp1:
        hints_en = st.toggle(
            "Enable Hint Ladder",
            value=bool(draft.get("hints_enabled", True)),
            key="draft_hints_enabled_ctrl",
        )
        draft["hints_enabled"] = bool(hints_en)
    with hp2:
        preset_opts = list(scoring.HINT_CREDIT_PRESETS.keys())
        cur_p = str(draft.get("credit_preset") or "standard")
        if cur_p not in preset_opts:
            cur_p = "standard"
        chosen_p = st.selectbox(
            "Hint Credit Schedule",
            options=preset_opts,
            index=preset_opts.index(cur_p),
            format_func=lambda k: scoring.HINT_CREDIT_PRESETS[k]["label"],
            key="draft_credit_preset_ctrl",
            disabled=not bool(hints_en),
        )
        draft["credit_preset"] = chosen_p

    # Validate & Publish Bar
    pub1, pub2 = st.columns([1.4, 1.0], gap="medium")
    with pub1:
        publish_clicked = st.button(
            "Validate & Publish Quiz",
            type="primary",
            key="publish_quiz_btn",
            width="stretch",
        )
    with pub2:
        try:
            draft_json = json.dumps(
                {
                    "subject": draft["subject"],
                    "topic": draft["topic"],
                    "description": draft.get("description", ""),
                    "difficulty": draft["difficulty"],
                    "questions": questions,
                },
                indent=2,
            )
        except Exception:
            draft_json = "{}"
        st.download_button(
            "Export JSON",
            data=draft_json,
            file_name=f"quiz_draft_{_slugify(str(draft['subject']))}.json",
            mime="application/json",
            key="export_json_btn",
            width="stretch",
        )

    if publish_clicked:
        _sync_draft_fields_from_widgets(draft)
        try:
            QuizRequest(
                subject=draft["subject"],
                topic=draft["topic"],
                difficulty=draft["difficulty"],
                num_questions=max(5, min(10, len(questions) if 5 <= len(questions) <= 10 else 5)),
            )
            payload = QuizPayload.model_validate(
                {
                    "subject": draft["subject"],
                    "topic": draft["topic"],
                    "difficulty": draft["difficulty"],
                    "questions": questions,
                }
            )
        except ValidationError as exc:
            st.markdown(
                render_alert(
                    "error",
                    "Draft Validation Failed — Cannot Publish",
                    " • ".join(friendly_errors(exc)),
                ),
                unsafe_allow_html=True,
            )
            return

        gen_res: GenerationResult | None = draft.get("gen_result")
        if draft.get("source_mode") == "AI" and gen_res is not None:
            meta: dict[str, Any] = {
                "mode": gen_res.mode,
                "model_used": config.redact_secret(gen_res.model_used),
                "validation_status": gen_res.validation_status,
                "latency_ms": gen_res.latency_ms,
                "raw_json": payload.model_dump_json(indent=2),
            }
        else:
            meta = {
                "mode": "MOCK_MODE",
                "model_used": "manual-author",
                "validation_status": "MANUAL_VALIDATED",
                "latency_ms": 0,
                "raw_json": payload.model_dump_json(indent=2),
            }

        try:
            from services.misconception_service import (
                normalize_misconception_label,
                propose_distractor_misconceptions_for_question,
            )

            intel_payload: list[dict[str, Any]] = []
            for q_raw in questions:
                corr_o = str(q_raw.get("correct_option", "A")).upper()
                manual_map = dict(q_raw.get("_manual_misc") or {})
                supplied_misc: list[dict[str, Any]] = []
                for opt_l in ("A", "B", "C", "D"):
                    if opt_l == corr_o:
                        continue
                    mm = manual_map.get(opt_l) or {}
                    norm_l = normalize_misconception_label(mm.get("label"))
                    if norm_l != "unclassified":
                        desc_v = str(mm.get("description") or "").strip() or (
                            f"Selecting option {opt_l} aligns with '{norm_l}' reasoning."
                        )
                        corr_v = str(mm.get("corrective_explanation") or "").strip() or str(
                            q_raw.get("explanation") or "Review the core rule."
                        )
                        supplied_misc.append(
                            {
                                "option_key": opt_l,
                                "misconception_label": norm_l,
                                "description": desc_v[:300],
                                "corrective_explanation": corr_v[:400],
                                "verified": True,
                                "source": "faculty",
                            }
                        )
                if not supplied_misc:
                    supplied_misc = propose_distractor_misconceptions_for_question(
                        q_raw,
                        subject=str(draft["subject"]),
                        topic=str(draft["topic"]),
                        use_live=False,
                    )
                intel_payload.append({"distractor_misconceptions": supplied_misc})

            saved_id = db.save_quiz(
                payload,
                meta=meta,
                description=str(draft.get("description", "")),
                hints_enabled=bool(draft.get("hints_enabled", True)),
                credit_preset=str(draft.get("credit_preset") or "standard"),
                intelligence_items=intel_payload,
            )
        except (sqlite3.Error, ValueError) as exc:
            st.markdown(
                render_alert("error", "Publish Failed", config.redact_secret(str(exc))),
                unsafe_allow_html=True,
            )
            return

        draft["published_quiz_id"] = saved_id
        draft["published_code"] = db.format_quiz_code(saved_id)
        st.session_state["studio_quiz_id"] = saved_id
        st.rerun()


def render() -> None:
    """Render Workspace 3B (Create Quiz: AI Quiz Generator & Manual Quiz Builder)."""
    draft = ensure_faculty_draft()

    pending_retry = st.session_state.pop("_pending_mock_retry", None)
    pending_desc = st.session_state.pop("_pending_mock_desc", "")
    if pending_retry is not None:
        try:
            retry_req = QuizRequest.model_validate(pending_retry)
            _load_generation_into_draft(retry_req, force_mock=True, description=str(pending_desc))
        except ValidationError as exc:
            st.session_state["studio_error"] = {
                "user_message": "Retry parameters failed validation.",
                "detail": " • ".join(friendly_errors(exc)),
                "request": pending_retry,
            }

    st.markdown(
        render_page_header(
            title="Create Quiz",
            subtitle="Author assessments using structured AI generation or the manual question builder, then review and publish.",
            eyebrow="FACULTY QUIZ BUILDER",
            pills_html=render_status_pill("PYDANTIC v2 VALIDATED", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    notice = st.session_state.pop("_builder_notice", None)
    if notice:
        st.markdown(render_alert(notice[0], "Draft Notice", notice[1]), unsafe_allow_html=True)

    if st.session_state.get("builder_mode") is None:
        st.session_state["builder_mode"] = st.session_state.get("_prev_builder_mode", "AI Quiz Generator")

    mode = st.segmented_control(
        "Creation Method",
        options=[
            "AI Quiz Generator",
            "Course-Grounded (Receipts)",
            "Manual Quiz Builder",
            "Receipts & Approval",
        ],
        key="builder_mode",
        on_change=_keep_builder_mode,
    ) or st.session_state.get("_prev_builder_mode", "AI Quiz Generator")

    if mode == "Receipts & Approval":
        from views import receipts as receipts_view

        receipts_view.render()
        return

    if "subject" not in st.session_state:
        st.session_state["subject"] = draft["subject"]
    if "topic" not in st.session_state:
        st.session_state["topic"] = draft["topic"]
    if st.session_state.get("difficulty") is None:
        st.session_state["difficulty"] = st.session_state.get("_prev_difficulty", draft["difficulty"])
    if "num_questions" not in st.session_state:
        st.session_state["num_questions"] = 5

    if mode == "AI Quiz Generator":
        cfg = config.get_llm_config()
        config_valid = len(config.validate_llm_config(cfg)) == 0
        force_mock = _effective_force_mock()
        conn_res = st.session_state.get("llm_connection_result")

        with st.container(border=True):
            eng_left, eng_right = st.columns([1.4, 0.9], gap="medium", vertical_alignment="bottom")
            with eng_left:
                desired_eng = "Mock Mode" if force_mock else "Live LLM"
                st.session_state["builder_engine_radio"] = desired_eng
                st.radio(
                    "Active Engine",
                    options=["Live LLM", "Mock Mode"],
                    horizontal=True,
                    disabled=not config_valid,
                    key="builder_engine_radio",
                    on_change=_sync_inline_engine,
                )
            with eng_right:
                if config_valid:
                    st.button(
                        "Test LLM Connection",
                        key="builder_test_conn_btn",
                        width="stretch",
                        on_click=_run_inline_connection_test,
                    )
                else:
                    st.caption("Live LLM unconfigured — running Mock Mode.")

            if conn_res is not None and config_valid:
                kind = "valid" if conn_res.ok else "error"
                st.caption(f"Connection Check ({conn_res.status}): {conn_res.message}")

            st.pills(
                "Quick-Fill Subject Presets",
                options=list(STUDIO_PRESETS.keys()),
                selection_mode="single",
                key="studio_preset_pills",
                on_change=_apply_studio_preset,
            )

            col_l, col_r = st.columns([1.4, 1.0], gap="large")
            with col_l:
                subject = st.text_input("Subject", key="subject")
                topic = st.text_input("Topic / Module", key="topic")
                description = st.text_input(
                    "Assessment Description (Optional)",
                    value=str(draft.get("description", "")),
                    key="builder_ai_desc",
                    placeholder="Brief faculty note displayed on student instructions",
                )
            with col_r:
                difficulty = st.segmented_control(
                    "Difficulty",
                    options=["Easy", "Medium"],
                    key="difficulty",
                    on_change=_keep_valid_difficulty,
                )
                num_questions = st.slider("Number of Questions", min_value=5, max_value=10, key="num_questions")

            draft["subject"] = subject
            draft["topic"] = topic
            draft["difficulty"] = difficulty or st.session_state.get("_prev_difficulty", "Easy")
            draft["description"] = description

            gen_clicked = st.button(
                "Generate Questions",
                type="secondary" if draft["questions"] else "primary",
                key="generate_btn",
                width="stretch",
            )

        validation_errors: list[str] = []
        if gen_clicked:
            active_diff = difficulty or st.session_state.get("_prev_difficulty", "Easy")
            try:
                req = QuizRequest(
                    subject=subject,
                    topic=topic,
                    difficulty=active_diff,  # type: ignore[arg-type]
                    num_questions=int(num_questions),
                )
                _load_generation_into_draft(req, force_mock=force_mock, description=description)
            except ValidationError as exc:
                st.session_state["studio_error"] = None
                validation_errors = friendly_errors(exc)

        if validation_errors:
            st.markdown(
                render_alert("error", "Invalid Quiz Parameters", " • ".join(validation_errors)),
                unsafe_allow_html=True,
            )
            return

        studio_error = st.session_state.get("studio_error")
        if studio_error:
            st.markdown(
                render_alert(
                    "error",
                    str(studio_error["user_message"]),
                    str(studio_error.get("detail") or "Retry or switch to Mock Mode."),
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Switch to Mock Mode and retry",
                key="switch_mock_retry_btn",
                width="stretch",
                on_click=_switch_to_mock_and_retry,
            )

        gen_res: GenerationResult | None = draft.get("gen_result")
        if draft.get("source_mode") == "AI" and gen_res is not None and draft["questions"]:
            res_pill = (
                render_status_pill("MOCK MODE (Demo-Safe)", kind="mock")
                if gen_res.mode == "MOCK_MODE"
                else render_status_pill("LIVE LLM", kind="live")
            )
            st.markdown(
                f'<div class="oa-pill-row" style="margin:8px 0;">'
                f"{res_pill} "
                f"{render_status_pill('Pydantic v2 Validated ✓', kind='valid')} "
                f"{render_status_pill(f'{gen_res.latency_ms:.1f} ms', kind='info')} "
                f"{render_status_pill(f'Model: {config.redact_secret(gen_res.model_used)}', kind='info')}</div>",
                unsafe_allow_html=True,
            )
            if gen_res.notice:
                st.markdown(render_alert("info", "Engine Notice", gen_res.notice), unsafe_allow_html=True)

            with st.expander("Pydantic JSON & Validation Inspector", expanded=False):
                st.markdown(
                    render_kpi_grid(
                        [
                            render_kpi_card("Validation", gen_res.validation_status, accent="mint"),
                            render_kpi_card("Latency", f"{gen_res.latency_ms:.1f} ms", accent="indigo"),
                            render_kpi_card("Attempts", str(gen_res.attempts), accent="live"),
                            render_kpi_card("Repaired", "Yes" if gen_res.repaired else "No", accent="amber" if gen_res.repaired else "slate"),
                        ],
                        cols=4,
                    ),
                    unsafe_allow_html=True,
                )
                st.code(gen_res.raw_json, language="json")
                st.code(json.dumps(QuizPayload.model_json_schema(), indent=2), language="json")
    elif mode == "Course-Grounded (Receipts)":
        _render_course_grounded_studio()
        return
    else:
        # Manual Quiz Builder header fields
        with st.container(border=True):
            mc1, mc2 = st.columns([1.4, 1.0], gap="large")
            with mc1:
                m_subj = st.text_input("Quiz Title / Subject", value=str(draft["subject"]), key="manual_subject_input")
                m_top = st.text_input("Topic", value=str(draft["topic"]), key="manual_topic_input")
                m_desc = st.text_area(
                    "Description (Optional)",
                    value=str(draft.get("description", "")),
                    key="manual_desc_input",
                    height=74,
                    placeholder="Instructions or learning outcomes shown before starting",
                )
            with mc2:
                opts_d = ["Easy", "Medium"]
                cur_d = str(draft.get("difficulty", "Easy"))
                m_diff = st.segmented_control(
                    "Difficulty",
                    options=opts_d,
                    default=cur_d if cur_d in opts_d else "Easy",
                    key="manual_difficulty_ctrl",
                )
                st.caption(
                    "Author 5–10 MCQs below, duplicate/reorder questions, preview student mode, then Validate & Publish."
                )
            draft["subject"] = m_subj
            draft["topic"] = m_top
            draft["description"] = m_desc
            if m_diff in opts_d:
                draft["difficulty"] = m_diff
            draft["source_mode"] = "MANUAL"

    _render_question_editor_and_preview(draft)


def _render_course_grounded_studio() -> None:
    """Grounded generation workspace anchored to Course Brain chunks, quotes, and quality auditing."""
    from services.document_ingestion import list_source_documents
    from services.grounded_generator import generate_grounded_quiz_draft
    from styles import render_provenance_badge, render_receipt_badge

    docs = list_source_documents(include_archived=False)
    indexed_docs = [d for d in docs if d["ingestion_status"] in ("indexed", "partial")]

    cfg = config.get_llm_config()
    config_valid = len(config.validate_llm_config(cfg)) == 0
    force_mock = _effective_force_mock()
    auditor_live = config.has_live_auditor() and not force_mock

    with st.container(border=True):
        st.markdown(
            f'<div class="oa-pill-row" style="margin-bottom:8px;">'
            f"{render_status_pill('MOCK MODE (Demo-Safe)' if force_mock else 'LIVE LLM GROUNDED', kind='mock' if force_mock else 'live')} "
            f"{render_status_pill('Auditor: AI_AUDITED' if auditor_live else 'Auditor: RULE-BASED', kind='live' if auditor_live else 'warn')} "
            f"{render_status_pill(f'Pass Threshold ≥ {config.get_audit_pass_threshold():.0f}', kind='info')}</div>",
            unsafe_allow_html=True,
        )

        if not indexed_docs:
            st.markdown(
                render_alert(
                    "warn",
                    "No Course Materials Indexed Yet",
                    "Upload PDF, DOCX, PPTX, TXT, MD, CSV, JSON, or XLSX syllabus files in **Course Brain** first. Grounded generation refuses when no supporting chunks exist.",
                ),
                unsafe_allow_html=True,
            )
            st.button(
                "Go to Course Brain Upload →",
                key="cg_go_cb_btn",
                on_click=_open_course_brain_from_builder,
            )

        doc_subjects = sorted({str(d["subject"]) for d in indexed_docs if str(d["subject"]).strip()})
        default_subj = st.session_state.get("cg_subject") or (doc_subjects[0] if doc_subjects else "Operating Systems")

        c1, c2 = st.columns([1.2, 1.2], gap="medium")
        with c1:
            cg_subj = st.text_input("Subject", value=str(default_subj), key="cg_subject")
            cg_topic = st.text_input(
                "Topic / Target Concept",
                value=st.session_state.get("cg_topic", "Deadlocks & Virtual Memory"),
                key="cg_topic",
            )
        with c2:
            doc_options = [int(d["document_id"]) for d in indexed_docs]
            doc_labels = {
                int(d["document_id"]): f"#{d['document_id']} · {d['original_filename']} ({d['subject']} · {d['chunk_count']} chunks)"
                for d in indexed_docs
            }
            selected_docs = st.multiselect(
                "Course Sources (leave empty for all indexed sources in course)",
                options=doc_options,
                format_func=lambda did: doc_labels.get(int(did), f"Doc #{did}"),
                key="cg_doc_multiselect",
            )
            cg_scope_all = st.checkbox(
                "Search across entire indexed Course Brain (ignore subject filter on source files)",
                value=True,
                key="cg_scope_all",
            )

        o1, o2, o3, o4 = st.columns([0.9, 1.0, 1.1, 0.9], gap="medium")
        with o1:
            cg_diff = st.segmented_control(
                "Difficulty",
                options=["Easy", "Medium"],
                default="Medium",
                key="cg_difficulty",
            ) or "Medium"
        with o2:
            cg_bloom = st.selectbox(
                "Bloom Level (Optional)",
                options=["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"],
                index=2,
                key="cg_bloom",
            )
        with o3:
            cg_style = st.selectbox(
                "Question Style (Optional)",
                options=["Conceptual", "Applied Scenario", "Code Tracing", "Definition & Recall"],
                key="cg_style",
            )
        with o4:
            cg_count = st.slider("Questions", min_value=5, max_value=10, value=5, key="cg_num_q")

        gen_grounded_clicked = st.button(
            "Generate Grounded Quiz Draft & Verify Receipts",
            type="primary",
            key="cg_generate_btn",
            width="stretch",
        )

    if gen_grounded_clicked:
        try:
            req = QuizRequest(
                subject=cg_subj,
                topic=cg_topic,
                difficulty=cg_diff,  # type: ignore[arg-type]
                num_questions=int(cg_count),
            )
        except ValidationError as exc:
            st.markdown(
                render_alert("error", "Invalid Grounded Quiz Input", " • ".join(friendly_errors(exc))),
                unsafe_allow_html=True,
            )
            return

        try:
            with st.spinner("Retrieving Course Brain chunks, grounding MCQs, checking verbatim quotes & auditing..."):
                outcome = generate_grounded_quiz_draft(
                    subject=req.subject,
                    topic=req.topic,
                    difficulty=req.difficulty,
                    num_questions=req.num_questions,
                    subject_scope=None if cg_scope_all else req.subject,
                    document_ids=selected_docs or None,
                    bloom_level=cg_bloom,
                    question_style=cg_style,
                    force_mock=force_mock,
                )
            st.session_state["cg_last_outcome"] = outcome.model_dump()
            st.session_state.pop("cg_gen_error", None)
        except QuizGenerationError as exc:
            st.session_state["cg_gen_error"] = {"msg": exc.user_message, "detail": exc.detail}
            st.session_state.pop("cg_last_outcome", None)
        except (ValueError, sqlite3.Error) as exc:
            st.session_state["cg_gen_error"] = {"msg": config.redact_secret(str(exc)), "detail": ""}

    cg_err = st.session_state.get("cg_gen_error")
    if cg_err:
        st.markdown(
            render_alert("error", "Grounded Generation Failed", f"{cg_err['msg']} {cg_err['detail']}".strip()),
            unsafe_allow_html=True,
        )

    last_out = st.session_state.get("cg_last_outcome")
    if last_out:
        if last_out["refused"]:
            st.markdown(
                render_alert("warn", "Grounded Generation Refused — Missing Source Support", str(last_out["refusal_reason"])),
                unsafe_allow_html=True,
            )
            return

        draft_id = int(last_out["draft_quiz_id"])
        gen_qs = list(last_out["generated_questions"])
        style_ids = list(last_out.get("style_example_ids") or [])
        ver_cnt = sum(1 for q in gen_qs if q.get("evidence_status") == "evidence_verified")
        pass_cnt = sum(1 for q in gen_qs if q.get("audit_verdict") == "pass")

        st.markdown(
            render_alert(
                "valid",
                f"Grounded Draft Quiz #{draft_id} Created — Ready for Faculty Receipts Review",
                f"{len(gen_qs)} question(s) persisted in `draft` status (`{last_out['mode']}`, "
                f"verified quotes: {ver_cnt}/{len(gen_qs)}, audit pass: {pass_cnt}/{len(gen_qs)}). "
                "Explicit approval is required in **Receipts & Approval** before students can attempt this quiz.",
            ),
            unsafe_allow_html=True,
        )
        st.caption(
            f"Prompt Version: `{last_out.get('prompt_version')}` · Model: `{last_out.get('model_used')}` · "
            f"Latency: `{last_out.get('latency_ms', 0):.1f} ms` · Few-Shot Style Example IDs (tone only): `{style_ids or 'None'}`"
        )

        a1, a2 = st.columns([1.4, 1.0], gap="medium")
        with a1:
            st.button(
                "Inspect Quotes & Approve in Receipts Queue →",
                type="primary",
                key=f"cg_open_rcpt_{draft_id}",
                width="stretch",
                on_click=_open_receipts_for_quiz,
                args=(draft_id,),
            )
        with a2:
            st.download_button(
                "Export Grounded Draft JSON",
                data=json.dumps(last_out["generated_questions"], default=str, indent=2),
                file_name=f"grounded_draft_{draft_id}.json",
                mime="application/json",
                key=f"cg_export_json_{draft_id}",
                width="stretch",
            )

        for idx, gq in enumerate(gen_qs, start=1):
            ev_refs = gq.get("evidence_refs") or []
            vm_flag = ev_refs[0]["verification_method"] if ev_refs else None
            aud_score = float(gq.get("quality_score") or 0.0)
            aud_verdict_txt = str(gq.get("audit_verdict") or "").upper()
            aud_lbl = f"Audit {aud_score:.1f}/100 ({aud_verdict_txt})"
            rep_lbl = f"Repairs: {int(gq.get('repair_count') or 0)}/1"
            st.markdown(
                f'<div class="oa-pill-row" style="margin:8px 0 4px 0;">'
                f"{render_provenance_badge(gq.get('provenance'), gq.get('review_status'))} "
                f"{render_receipt_badge(gq.get('evidence_status'), gq.get('review_status'), vm_flag)} "
                f"{render_status_pill(aud_lbl, kind='valid' if gq.get('audit_verdict') == 'pass' else 'warn')} "
                f"{render_status_pill(rep_lbl, kind='info')}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                render_question_card(idx, len(gen_qs), gq, cg_diff, show_answer=True),
                unsafe_allow_html=True,
            )
