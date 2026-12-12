"""QuizForge AI — Obsidian Academic Assessment Studio (Streamlit Frontend).

Provides four cohesive workspaces backed by Pydantic v2 validation, an
OpenAI-compatible LLM service with Mock Mode fallback, and SQLite persistence:
  1. Generate Quiz (Studio)
  2. Take Quiz (Student Arena: Focus Mode & Exam Sheet Mode)
  3. History & Review (Analytics)
  4. Database & Validation Lab
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError
import streamlit as st

from db import (
    get_all_attempts,
    get_all_quizzes,
    get_attempt_details,
    get_dashboard_stats,
    get_quiz_with_questions,
    get_table_preview,
    init_db,
    resolve_db_path,
    save_attempt,
    save_quiz,
)
from llm_service import LLMGenerationError, generate_quiz, get_llm_runtime_config
from mock_bank import SUPPORTED_MOCK_SUBJECTS
from schemas import (
    QuizPayload,
    QuizRequest,
    evaluate_quiz_attempt,
    format_attempt_report_markdown,
)
from seed_db import seed_database
from styles import (
    inject_custom_css,
    render_attempt_list_card,
    render_banner,
    render_hero,
    render_kpi_card,
    render_progress_bar,
    render_question_card,
    render_review_card,
    render_score_ring,
    render_sidebar_brand,
    render_sidebar_telemetry,
    render_status_pill,
)

WORKSPACES: tuple[str, ...] = (
    "1 · Generate Quiz",
    "2 · Take Quiz",
    "3 · History & Review",
    "4 · DB & Validation Lab",
)

SUBJECT_PRESETS: tuple[tuple[str, str], ...] = (
    ("Python Basics", "Lists, Dictionaries & Mutability"),
    ("SQL Fundamentals", "Joins, Aggregations & NULL Semantics"),
    ("Data Structures", "Trees, Heaps & Graph Traversal"),
    ("Operating Systems", "Processes, Deadlocks & Virtual Memory"),
    ("LLM Fundamentals", "Attention, Tokenization & RAG"),
)

_INVALID_VALIDATION_CASES: dict[str, dict[str, Any]] = {
    "Invalid Answer Key ('E') + Duplicate Options": {
        "subject": "Python Basics",
        "topic": "Schema Failure Simulation",
        "difficulty": "Easy",
        "questions": [
            {
                "question_text": "Which keyword defines a function in Python?",
                "option_a": "def",
                "option_b": "DEF",
                "option_c": "function",
                "option_d": "lambda",
                "correct_option": "E",
                "explanation": "Too short",
            }
        ],
    },
    "Too Few Questions (3 instead of 5–10)": {
        "subject": "SQL Fundamentals",
        "topic": "Count Bounds Enforcement",
        "difficulty": "Medium",
        "questions": [
            {
                "question_text": f"Sample SQL validation check question number {i}?",
                "option_a": f"Choice Alpha {i}",
                "option_b": f"Choice Beta {i}",
                "option_c": f"Choice Gamma {i}",
                "option_d": f"Choice Delta {i}",
                "correct_option": "A",
                "explanation": "This explanation meets length requirements to isolate the list length failure.",
            }
            for i in range(1, 4)
        ],
    },
}


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "quiz"


def _format_pydantic_errors(exc: ValidationError) -> str:
    lines: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "payload"
        lines.append(f"{loc}: {err.get('msg', 'Invalid input')}")
    return " | ".join(lines)


def _init_session_state() -> None:
    """Initialize required Streamlit session keys once per browser session."""
    if "db_bootstrapped" not in st.session_state:
        init_db()
        st.session_state["db_bootstrapped"] = True

    defaults: dict[str, Any] = {
        "active_workspace": WORKSPACES[0],
        "gen_subject": "Python Basics",
        "gen_topic": "Lists, Dictionaries & Mutability",
        "gen_difficulty": "Easy",
        "gen_num_questions": 5,
        "last_generated": None,
        "gen_error": None,
        "arena_quiz_id": None,
        "arena_loaded_quiz_id": None,
        "arena_student_name": "Ananya Deshmukh",
        "arena_view_mode": "Focus Mode (One-by-One)",
        "arena_answers": {},
        "arena_q_index": 0,
        "arena_submitted_attempt_id": None,
        "arena_confirm_partial": False,
        "arena_blank_warning": False,
        "history_attempt_id": None,
        "seed_notice": None,
        "validation_lab_result": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


# --- Callback Helpers (Run prior to widget re-instantiation) ---


def _apply_subject_preset(subject: str, topic: str) -> None:
    st.session_state["gen_subject"] = subject
    st.session_state["gen_topic"] = topic
    st.session_state["gen_error"] = None
    st.session_state["active_workspace"] = WORKSPACES[0]


def _launch_quiz_in_arena(quiz_id: int) -> None:
    st.session_state["active_workspace"] = WORKSPACES[1]
    st.session_state["arena_quiz_id"] = quiz_id
    st.session_state["arena_loaded_quiz_id"] = quiz_id
    _reset_arena_attempt()


def _reset_arena_attempt() -> None:
    st.session_state["arena_answers"] = {}
    st.session_state["arena_q_index"] = 0
    st.session_state["arena_submitted_attempt_id"] = None
    st.session_state["arena_confirm_partial"] = False
    st.session_state["arena_blank_warning"] = False
    for key in [k for k in st.session_state.keys() if str(k).startswith("arena_radio_")]:
        del st.session_state[key]


def _sync_radio_answer(question_id: int, radio_key: str) -> None:
    choice = st.session_state.get(radio_key)
    if choice in ("A", "B", "C", "D"):
        st.session_state["arena_answers"][question_id] = choice
        st.session_state["arena_blank_warning"] = False
        st.session_state["arena_confirm_partial"] = False


def _set_focus_question(index: int) -> None:
    st.session_state["arena_q_index"] = index


def _select_history_attempt(attempt_id: int) -> None:
    st.session_state["history_attempt_id"] = attempt_id


def _handle_seed_db() -> None:
    summary = seed_database()
    st.session_state["seed_notice"] = (
        f"Seeded {summary['quizzes_inserted']} new quizzes and "
        f"{summary['attempts_inserted']} attempts "
        f"(Totals: {summary['total_quizzes']} quizzes, "
        f"{summary['total_questions']} questions, {summary['total_attempts']} attempts)."
    )


def _render_sidebar(runtime_cfg: dict[str, Any]) -> bool:
    """Render the Control Center sidebar and return whether Mock Mode is active."""
    with st.sidebar:
        st.markdown(render_sidebar_brand(), unsafe_allow_html=True)

        # Live vs Mock Mode Control
        st.markdown("**Runtime Inference Engine**")
        if runtime_cfg["has_api_key"]:
            force_mock = st.toggle(
                "Mock Mode (Demo-Safe)",
                value=False,
                key="sidebar_force_mock",
                help="Toggle between your configured OpenAI-compatible endpoint and offline curated Mock Mode.",
            )
            if force_mock:
                st.markdown(render_status_pill("MOCK MODE", tone="amber", icon="◆"), unsafe_allow_html=True)
                st.caption("Demo-Safe override active. Using deterministic university MCQ bank.")
            else:
                st.markdown(render_status_pill("LIVE LLM", tone="indigo", icon="●"), unsafe_allow_html=True)
                st.caption(
                    f"Connected to `{runtime_cfg['configured_model']}` via `{runtime_cfg['endpoint_host']}`."
                )
        else:
            st.toggle(
                "Mock Mode (Demo-Safe)",
                value=True,
                disabled=True,
                key="sidebar_force_mock_locked",
                help="Set LLM_API_KEY in .env to enable Live LLM mode.",
            )
            force_mock = True
            st.markdown(render_status_pill("MOCK MODE", tone="amber", icon="◆"), unsafe_allow_html=True)
            st.caption("No `LLM_API_KEY` detected in `.env`. Running offline with curated & adaptive MCQs.")

        st.divider()

        # Quick-Fill Subject Presets
        st.markdown("**Quick-Fill Mandatory Presets**")
        st.caption("1-click studio fill for core evaluation subjects:")
        for idx, (subj, topic) in enumerate(SUBJECT_PRESETS):
            st.button(
                f"{subj}",
                key=f"preset_btn_{idx}",
                width="stretch",
                on_click=_apply_subject_preset,
                args=(subj, topic),
            )

        st.divider()

        # Live DB Counters + Seed Trigger
        stats = get_dashboard_stats()
        st.markdown("**Live SQLite Telemetry**")
        st.markdown(
            render_sidebar_telemetry(
                stats["total_quizzes"],
                stats["total_questions"],
                stats["total_attempts"],
            ),
            unsafe_allow_html=True,
        )
        st.button(
            "Seed Sample Data",
            key="sidebar_seed_btn",
            width="stretch",
            on_click=_handle_seed_db,
        )
        seed_notice = st.session_state.pop("seed_notice", None)
        if seed_notice:
            st.success(seed_notice)

    return bool(force_mock)


def _execute_quiz_generation(req: QuizRequest, *, force_mock: bool) -> None:
    """Invoke LLM/Mock service, persist validated quiz, and update Studio state."""
    st.session_state["gen_error"] = None
    try:
        with st.spinner("Synthesizing conceptual MCQs & validating Pydantic v2 contract..."):
            payload, meta = generate_quiz(req, force_mock=force_mock)
        quiz_id = save_quiz(payload)
        st.session_state["last_generated"] = {
            "quiz_id": quiz_id,
            "payload": payload,
            "meta": meta,
        }
    except LLMGenerationError as exc:
        st.session_state["gen_error"] = {
            "message": str(exc),
            "request": req.model_dump(),
        }


def _render_generate_workspace(force_mock: bool) -> None:
    """Workspace 1 — Faculty Quiz Studio with Pydantic Schema Inspector & Export."""
    mode_pill = (
        render_status_pill("MOCK MODE", tone="amber", icon="◆")
        if force_mock
        else render_status_pill("LIVE LLM", tone="indigo", icon="●")
    )
    schema_pill = render_status_pill("PYDANTIC v2 CONTRACT", tone="emerald", icon="✓")
    st.markdown(
        render_hero(
            "Faculty Quiz Studio",
            "Author conceptually rigorous undergraduate assessments backed by strict Pydantic v2 JSON validation and instant SQLite persistence.",
            eyebrow="WORKSPACE 01 · GENERATION STUDIO",
            badges_html=f"{mode_pill} {schema_pill}",
        ),
        unsafe_allow_html=True,
    )

    if force_mock:
        st.markdown(
            render_banner(
                "Mock Mode Active (Deterministic Academic Engine)",
                "Generating validated MCQs offline using curated university banks (Python Basics, SQL Fundamentals, Data Structures, Operating Systems, LLM Fundamentals) plus dynamic synthesis for any custom topic.",
                tone="amber",
            ),
            unsafe_allow_html=True,
        )

    with st.container(key="bento_panel_studio"):
        col_left, col_right = st.columns([1.3, 1.0], gap="large")
        with col_left:
            subject = st.text_input(
                "Subject",
                key="gen_subject",
                placeholder="e.g., Python Basics, SQL Fundamentals, Quantum Computing",
            )
            st.caption(
                "Suggestions: " + " · ".join(SUPPORTED_MOCK_SUBJECTS) + " (or any custom subject)"
            )
            topic = st.text_input(
                "Topic / Lecture Module",
                key="gen_topic",
                placeholder="e.g., Closures, Mutability & Generators",
            )
        with col_right:
            difficulty = st.segmented_control(
                "Difficulty Tier",
                options=["Easy", "Medium"],
                selection_mode="single",
                required=True,
                key="gen_difficulty",
            )
            num_questions = st.slider(
                "Number of Questions",
                min_value=5,
                max_value=10,
                key="gen_num_questions",
            )
            st.caption("Strict schema constraint: 5 to 10 validated conceptual MCQs.")

        generate_clicked = st.button(
            "Generate Structured Quiz",
            type="primary",
            width="stretch",
            key="studio_generate_btn",
        )

    if generate_clicked:
        try:
            validated_req = QuizRequest(
                subject=subject,
                topic=topic,
                difficulty=difficulty,  # type: ignore[arg-type]
                num_questions=num_questions,
            )
            _execute_quiz_generation(validated_req, force_mock=force_mock)
        except ValidationError as exc:
            st.session_state["gen_error"] = None
            st.markdown(
                render_banner(
                    "Invalid Quiz Parameters",
                    _format_pydantic_errors(exc),
                    tone="rose",
                ),
                unsafe_allow_html=True,
            )

    if st.session_state.get("gen_error"):
        err_info = st.session_state["gen_error"]
        st.markdown(
            render_banner("Live Generation Failed", err_info["message"], tone="rose"),
            unsafe_allow_html=True,
        )
        if st.button("Retry in Mock Mode Instead", key="studio_mock_fallback_btn"):
            fallback_req = QuizRequest.model_validate(err_info["request"])
            _execute_quiz_generation(fallback_req, force_mock=True)
            st.rerun()

    generated = st.session_state.get("last_generated")
    if not generated:
        return

    payload: QuizPayload = generated["payload"]
    meta: dict[str, Any] = generated["meta"]
    quiz_id: int = generated["quiz_id"]

    st.markdown("### Generated Assessment Preview")

    badge_mode = (
        render_status_pill("MOCK MODE", tone="amber", icon="◆")
        if meta["mode"] == "MOCK_MODE"
        else render_status_pill("LIVE LLM", tone="indigo", icon="●")
    )
    badge_pydantic = render_status_pill("Pydantic v2 Schema Validated ✓", tone="emerald")
    badge_latency = render_status_pill(f"{meta['latency_ms']} ms", tone="slate")
    badge_db = render_status_pill(f"Saved · Quiz #{quiz_id}", tone="indigo")
    st.markdown(
        f'<div class="oa-pill-row" style="margin-bottom:14px;">'
        f"{badge_mode} {badge_pydantic} {badge_latency} {badge_db}</div>",
        unsafe_allow_html=True,
    )

    act_col1, act_col2, act_col3 = st.columns([1.4, 1.0, 1.0], gap="medium")
    with act_col1:
        st.button(
            "Launch This Quiz →",
            type="primary",
            width="stretch",
            key="studio_launch_quiz_btn",
            on_click=_launch_quiz_in_arena,
            args=(quiz_id,),
        )
    with act_col2:
        st.download_button(
            "Export Quiz (JSON)",
            data=payload.model_dump_json(indent=2),
            file_name=f"quiz_{quiz_id}_{_slugify(payload.subject)}.json",
            mime="application/json",
            width="stretch",
            key="studio_export_json_btn",
        )
    with act_col3:
        show_answer_key = st.toggle(
            "Faculty Answer Key",
            value=False,
            key="studio_show_key_toggle",
        )

    with st.expander("Pydantic JSON Schema & Validation Inspector", expanded=False):
        ins_c1, ins_c2, ins_c3 = st.columns(3)
        with ins_c1:
            st.markdown(
                render_kpi_card("Validation Status", str(meta["validation_status"]), tone="emerald"),
                unsafe_allow_html=True,
            )
        with ins_c2:
            st.markdown(
                render_kpi_card("Engine / Model", str(meta["model_used"]), tone="indigo"),
                unsafe_allow_html=True,
            )
        with ins_c3:
            st.markdown(
                render_kpi_card("Question Count", f"{len(payload.questions)} MCQs", tone="slate"),
                unsafe_allow_html=True,
            )
        st.markdown("**Validated Structured JSON Output**")
        st.json(json.loads(meta["raw_json"]))

    total_q = len(payload.questions)
    for idx, q in enumerate(payload.questions, start=1):
        st.markdown(
            render_question_card(
                idx,
                total_q,
                q.question_text,
                options={
                    "A": q.option_a,
                    "B": q.option_b,
                    "C": q.option_c,
                    "D": q.option_d,
                },
                difficulty=payload.difficulty,
                show_answer_key=show_answer_key,
                correct_option=q.correct_option,
                explanation=q.explanation,
                show_inline_options=True,
            ),
            unsafe_allow_html=True,
        )


def _render_question_selector(question: dict[str, Any], order_num: int, total: int, difficulty: str) -> None:
    """Render a question header card + interactive styled A/B/C/D option cards."""
    qid = int(question["question_id"])
    st.markdown(
        render_question_card(
            order_num,
            total,
            question["question_text"],
            difficulty=difficulty,
            show_inline_options=False,
        ),
        unsafe_allow_html=True,
    )

    options = ["A", "B", "C", "D"]
    saved_choice = st.session_state["arena_answers"].get(qid)
    selected_idx = options.index(saved_choice) if saved_choice in options else None
    radio_key = f"arena_radio_{qid}"

    with st.container(key=f"quiz_choice_{qid}"):
        st.radio(
            label=f"Select answer for Question {order_num}",
            options=options,
            index=selected_idx,
            format_func=lambda opt: f"{opt}.  {question[f'option_{opt.lower()}']}",
            key=radio_key,
            on_change=_sync_radio_answer,
            args=(qid, radio_key),
            label_visibility="collapsed",
        )


def _render_results_dashboard(attempt_id: int) -> None:
    """Render celebratory Results Bento Dashboard after quiz submission."""
    details = get_attempt_details(attempt_id)
    if details is None:
        st.warning("Could not load submitted attempt details.")
        return

    tier = details["mastery_badge"]
    st.markdown("### Assessment Complete — Score & Mastery Breakdown")

    ring_col, kpi1_col, kpi2_col, kpi3_col = st.columns([1.45, 1.0, 1.0, 1.0], gap="medium")
    with ring_col:
        st.markdown(
            render_score_ring(
                details["percentage"],
                details["score"],
                details["total_questions"],
                tier,
            ),
            unsafe_allow_html=True,
        )
    with kpi1_col:
        st.markdown(
            render_kpi_card(
                "Correct",
                str(details["correct_count"]),
                delta=f"of {details['total_questions']} items",
                tone="emerald",
            ),
            unsafe_allow_html=True,
        )
    with kpi2_col:
        st.markdown(
            render_kpi_card(
                "Incorrect",
                str(details["incorrect_count"]),
                delta="Needs concept review" if details["incorrect_count"] else "Zero mistakes",
                tone="rose",
            ),
            unsafe_allow_html=True,
        )
    with kpi3_col:
        st.markdown(
            render_kpi_card(
                "Unanswered",
                str(details["unanswered_count"]),
                delta=f"Mode: {details['runner_mode']}",
                tone="amber",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
    st.markdown(
        render_progress_bar(
            details["correct_count"],
            details["total_questions"],
            label=f"Accuracy Score ({details['percentage']:.1f}%)",
        ),
        unsafe_allow_html=True,
    )

    ctl_c1, ctl_c2, ctl_c3 = st.columns([1.4, 1.1, 0.9], gap="medium")
    with ctl_c1:
        review_filter = st.segmented_control(
            "Filter Breakdown",
            ["All Questions", "Incorrect Only"],
            default="All Questions",
            required=True,
            key="arena_results_filter",
        )
    with ctl_c2:
        md_report = format_attempt_report_markdown(details)
        st.download_button(
            "Download Review Report (.md)",
            data=md_report,
            file_name=f"attempt_{attempt_id}_{_slugify(details['student_name'])}.md",
            mime="text/markdown",
            type="primary",
            width="stretch",
            key="arena_download_report_btn",
        )
    with ctl_c3:
        st.button(
            "Retake Quiz",
            width="stretch",
            key="arena_retake_btn",
            on_click=_reset_arena_attempt,
        )

    items = details["review_items"]
    if review_filter == "Incorrect Only":
        items = [item for item in items if not item["is_correct"]]

    if not items:
        st.markdown(
            render_banner(
                "100% Accuracy Achieved",
                "Zero incorrect or unanswered items on this assessment. Switch to 'All Questions' to review every faculty explanation.",
                tone="emerald",
            ),
            unsafe_allow_html=True,
        )
        return

    for item in items:
        st.markdown(
            render_review_card(
                item["question_number"],
                item["question_text"],
                options={
                    "A": item["option_a"],
                    "B": item["option_b"],
                    "C": item["option_c"],
                    "D": item["option_d"],
                },
                selected_option=item["selected_option"],
                correct_option=item["correct_option"],
                explanation=item["explanation"],
            ),
            unsafe_allow_html=True,
        )


def _render_take_quiz_workspace() -> None:
    """Workspace 2 — Student Arena supporting Focus Mode & Exam Sheet Mode."""
    st.markdown(
        render_hero(
            "Student Assessment Arena",
            "Complete saved university quizzes in distraction-free Focus Mode or full Exam Sheet Mode with instant deterministic scoring.",
            eyebrow="WORKSPACE 02 · STUDENT ARENA",
            badges_html=render_status_pill("DUAL RUNNER READY", tone="indigo", icon="▸"),
        ),
        unsafe_allow_html=True,
    )

    quizzes = get_all_quizzes()
    if not quizzes:
        st.markdown(
            render_banner(
                "No Quizzes Available Yet",
                "Generate a new quiz in Workspace 1 or click 'Seed Sample Data' in the sidebar to begin.",
                tone="amber",
            ),
            unsafe_allow_html=True,
        )
        return

    quiz_lookup = {int(q["quiz_id"]): q for q in quizzes}
    quiz_ids = list(quiz_lookup.keys())

    if st.session_state["arena_quiz_id"] not in quiz_lookup:
        st.session_state["arena_quiz_id"] = quiz_ids[0]

    with st.container(key="bento_panel_arena_setup"):
        top_c1, top_c2, top_c3 = st.columns([1.8, 1.0, 1.2], gap="medium")
        with top_c1:
            selected_quiz_id = st.selectbox(
                "Choose Assessment",
                options=quiz_ids,
                key="arena_quiz_id",
                format_func=lambda qid: (
                    f"#{qid} · {quiz_lookup[qid]['subject']} — {quiz_lookup[qid]['topic']} "
                    f"({quiz_lookup[qid]['difficulty']} · {quiz_lookup[qid]['question_count']} Qs)"
                ),
            )
        with top_c2:
            student_name = st.text_input(
                "Student Name",
                key="arena_student_name",
                placeholder="Enter full name...",
            )
        with top_c3:
            view_mode = st.segmented_control(
                "Runner Layout",
                options=[
                    "Focus Mode (One-by-One)",
                    "Exam Sheet Mode (All Questions)",
                ],
                selection_mode="single",
                required=True,
                key="arena_view_mode",
            )

    # Reset transient quiz state if user switched to a different quiz in dropdown.
    if st.session_state["arena_loaded_quiz_id"] != selected_quiz_id:
        st.session_state["arena_loaded_quiz_id"] = selected_quiz_id
        _reset_arena_attempt()

    submitted_attempt_id = st.session_state.get("arena_submitted_attempt_id")
    if submitted_attempt_id is not None:
        _render_results_dashboard(int(submitted_attempt_id))
        return

    quiz_data = get_quiz_with_questions(int(selected_quiz_id))
    if not quiz_data or not quiz_data["questions"]:
        st.error("Selected quiz contains no questions.")
        return

    questions = quiz_data["questions"]
    total_q = len(questions)
    answered_count = sum(
        1
        for q in questions
        if st.session_state["arena_answers"].get(int(q["question_id"])) in ("A", "B", "C", "D")
    )

    st.markdown(
        render_progress_bar(
            answered_count,
            total_q,
            label=f"Live Progress · {answered_count} / {total_q} Answered",
        ),
        unsafe_allow_html=True,
    )

    if view_mode.startswith("Focus Mode"):
        # Question Jump Pill Matrix
        jump_cols = st.columns(total_q)
        current_idx = max(0, min(int(st.session_state["arena_q_index"]), total_q - 1))
        st.session_state["arena_q_index"] = current_idx

        for idx, q in enumerate(questions):
            qid = int(q["question_id"])
            is_answered = st.session_state["arena_answers"].get(qid) in ("A", "B", "C", "D")
            is_current = idx == current_idx
            marker = "✓" if is_answered else "•"
            with jump_cols[idx]:
                st.button(
                    f"{idx + 1} {marker}",
                    key=f"arena_jump_{qid}",
                    type="primary" if is_current else "secondary",
                    width="stretch",
                    on_click=_set_focus_question,
                    args=(idx,),
                )

        active_q = questions[current_idx]
        _render_question_selector(active_q, current_idx + 1, total_q, quiz_data["difficulty"])

        nav_prev, nav_mid, nav_next = st.columns([1.0, 1.4, 1.0], gap="medium")
        with nav_prev:
            st.button(
                "← Previous",
                disabled=(current_idx == 0),
                width="stretch",
                key="arena_prev_btn",
                on_click=_set_focus_question,
                args=(max(0, current_idx - 1),),
            )
        with nav_mid:
            st.markdown(
                f"<div style='text-align:center;color:#94A3B8;padding-top:8px;' class='oa-mono'>"
                f"Question {current_idx + 1} of {total_q}</div>",
                unsafe_allow_html=True,
            )
        with nav_next:
            st.button(
                "Next →",
                disabled=(current_idx >= total_q - 1),
                width="stretch",
                key="arena_next_btn",
                on_click=_set_focus_question,
                args=(min(total_q - 1, current_idx + 1),),
            )
    else:
        for idx, q in enumerate(questions, start=1):
            _render_question_selector(q, idx, total_q, quiz_data["difficulty"])

    st.divider()

    # Submission Controls & Unanswered Safeguard
    cleaned_student = " ".join(student_name.strip().split())
    if st.session_state.get("arena_blank_warning"):
        st.markdown(
            render_banner(
                "No Answers Selected",
                "Select at least one answer before submitting your assessment.",
                tone="rose",
            ),
            unsafe_allow_html=True,
        )

    def _finalize_submission() -> None:
        evaluation = evaluate_quiz_attempt(questions, st.session_state["arena_answers"])
        answers_payload = {
            "runner_mode": (
                "Focus Mode" if view_mode.startswith("Focus Mode") else "Exam Sheet Mode"
            ),
            "correct_count": evaluation.correct_count,
            "incorrect_count": evaluation.incorrect_count,
            "unanswered_count": evaluation.unanswered_count,
            "mastery_badge": evaluation.mastery_badge,
            "answers": [item.model_dump() for item in evaluation.answers],
        }
        attempt_id = save_attempt(
            quiz_id=int(selected_quiz_id),
            student_name=cleaned_student,
            score=evaluation.score,
            total_questions=evaluation.total_questions,
            percentage=evaluation.percentage,
            answers_json=answers_payload,
        )
        st.session_state["arena_submitted_attempt_id"] = attempt_id
        st.session_state["arena_confirm_partial"] = False
        st.session_state["arena_blank_warning"] = False
        st.rerun()

    if st.session_state.get("arena_confirm_partial"):
        unanswered_total = total_q - answered_count
        st.markdown(
            render_banner(
                "Unanswered Questions Remaining",
                f"You currently have {unanswered_total} unanswered question(s). Confirm submission to score unanswered items as 0, or continue completing the quiz.",
                tone="amber",
            ),
            unsafe_allow_html=True,
        )
        c_ok, c_cancel = st.columns(2)
        with c_ok:
            if st.button("Confirm & Submit Anyway", type="primary", width="stretch", key="arena_confirm_sub_btn"):
                if not cleaned_student:
                    st.error("Please enter a valid Student Name.")
                else:
                    _finalize_submission()
        with c_cancel:
            if st.button("Return to Quiz", width="stretch", key="arena_cancel_sub_btn"):
                st.session_state["arena_confirm_partial"] = False
                st.rerun()
    else:
        if st.button("Submit Quiz for Grading", type="primary", width="stretch", key="arena_submit_btn"):
            if not cleaned_student:
                st.markdown(
                    render_banner(
                        "Student Name Required",
                        "Enter a non-empty Student Name before submitting your quiz attempt.",
                        tone="rose",
                    ),
                    unsafe_allow_html=True,
                )
            elif answered_count == 0:
                st.session_state["arena_blank_warning"] = True
                st.rerun()
            elif answered_count < total_q:
                st.session_state["arena_confirm_partial"] = True
                st.rerun()
            else:
                _finalize_submission()


def _render_history_workspace() -> None:
    """Workspace 3 — Attempt History, Analytics Bento Row, and Full Question Review."""
    st.markdown(
        render_hero(
            "History & Review Analytics",
            "Track student performance across assessments, filter missed concepts, and export structured Markdown study reports.",
            eyebrow="WORKSPACE 03 · ANALYTICS & REVIEW",
            badges_html=render_status_pill("SQLITE TELEMETRY", tone="emerald", icon="●"),
        ),
        unsafe_allow_html=True,
    )

    stats = get_dashboard_stats()
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        st.markdown(
            render_kpi_card("Total Attempts", str(stats["total_attempts"]), tone="indigo"),
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            render_kpi_card(
                "Average Score",
                f"{stats['avg_percentage']:.1f}%",
                delta=f"Peak: {stats['best_percentage']:.1f}%",
                tone="emerald",
            ),
            unsafe_allow_html=True,
        )
    with k3:
        best_delta = (
            f"Avg {stats['best_subject_avg']:.1f}%"
            if stats["total_attempts"] > 0
            else "No attempts recorded"
        )
        st.markdown(
            render_kpi_card("Best Subject", str(stats["best_subject"]), delta=best_delta, tone="amber"),
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            render_kpi_card(
                "Quizzes Created",
                str(stats["total_quizzes"]),
                delta=f"{stats['total_questions']} total MCQs",
                tone="slate",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    attempts = get_all_attempts()
    if not attempts:
        st.markdown(
            render_banner(
                "No Attempts Recorded Yet",
                "Complete an assessment in Workspace 2 or seed sample attempts from the sidebar to review analytics.",
                tone="amber",
            ),
            unsafe_allow_html=True,
        )
        return

    attempt_ids = [int(a["attempt_id"]) for a in attempts]
    if st.session_state["history_attempt_id"] not in attempt_ids:
        st.session_state["history_attempt_id"] = attempt_ids[0]

    left_col, right_col = st.columns([1.05, 1.45], gap="large")
    with left_col:
        st.markdown("### Past Attempts")
        for attempt in attempts:
            aid = int(attempt["attempt_id"])
            is_selected = aid == st.session_state["history_attempt_id"]
            st.markdown(
                render_attempt_list_card(attempt, is_selected=is_selected),
                unsafe_allow_html=True,
            )
            st.button(
                "Selected for Review" if is_selected else f"Inspect Attempt #{aid} →",
                key=f"hist_select_btn_{aid}",
                type="primary" if is_selected else "secondary",
                width="stretch",
                on_click=_select_history_attempt,
                args=(aid,),
            )

    with right_col:
        selected_id = int(st.session_state["history_attempt_id"])
        details = get_attempt_details(selected_id)
        if details is None:
            st.warning("Unable to load attempt details.")
            return

        st.markdown(f"### Attempt #{selected_id} · Detailed Review")
        st.markdown(
            render_score_ring(
                details["percentage"],
                details["score"],
                details["total_questions"],
                details["mastery_badge"],
            ),
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

        f_col1, f_col2 = st.columns([1.2, 1.0], gap="medium")
        with f_col1:
            hist_filter = st.segmented_control(
                "Review Filter",
                ["All Questions", "Incorrect Only"],
                default="All Questions",
                required=True,
                key=f"hist_filter_{selected_id}",
            )
        with f_col2:
            st.download_button(
                "Download Review Report (.md)",
                data=format_attempt_report_markdown(details),
                file_name=f"attempt_{selected_id}_{_slugify(details['student_name'])}.md",
                mime="text/markdown",
                type="primary",
                width="stretch",
                key=f"hist_download_md_{selected_id}",
            )

        review_items = details["review_items"]
        if hist_filter == "Incorrect Only":
            review_items = [item for item in review_items if not item["is_correct"]]

        if not review_items:
            st.markdown(
                render_banner(
                    "Zero Missed Questions",
                    f"{details['student_name']} answered every question correctly on this assessment.",
                    tone="emerald",
                ),
                unsafe_allow_html=True,
            )
        else:
            for item in review_items:
                st.markdown(
                    render_review_card(
                        item["question_number"],
                        item["question_text"],
                        options={
                            "A": item["option_a"],
                            "B": item["option_b"],
                            "C": item["option_c"],
                            "D": item["option_d"],
                        },
                        selected_option=item["selected_option"],
                        correct_option=item["correct_option"],
                        explanation=item["explanation"],
                    ),
                    unsafe_allow_html=True,
                )


def _render_db_validation_workspace() -> None:
    """Workspace 4 — Live SQLite Explorer & Interactive Pydantic Validation Lab."""
    st.markdown(
        render_hero(
            "Database & Validation Lab",
            "Inspect live normalized SQLite tables (`quizzes`, `questions`, `attempts`) and verify Pydantic v2 rejection of malformed AI payloads.",
            eyebrow="WORKSPACE 04 · AUDITABILITY & QA",
            badges_html=render_status_pill("PRAGMA FOREIGN_KEYS = ON", tone="emerald", icon="✓"),
        ),
        unsafe_allow_html=True,
    )

    db_path = resolve_db_path()
    stats = get_dashboard_stats()
    d1, d2, d3, d4 = st.columns(4, gap="medium")
    with d1:
        st.markdown(
            render_kpi_card("SQLite File", db_path.name, delta=str(db_path.parent), tone="indigo"),
            unsafe_allow_html=True,
        )
    with d2:
        st.markdown(
            render_kpi_card("quizzes rows", str(stats["total_quizzes"]), tone="emerald"),
            unsafe_allow_html=True,
        )
    with d3:
        st.markdown(
            render_kpi_card("questions rows", str(stats["total_questions"]), tone="amber"),
            unsafe_allow_html=True,
        )
    with d4:
        st.markdown(
            render_kpi_card("attempts rows", str(stats["total_attempts"]), tone="slate"),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    with st.container(key="bento_panel_db_explorer"):
        st.markdown("### Live SQLite Table Explorer")
        t_col1, t_col2, t_col3 = st.columns([1.8, 0.8, 0.8], gap="medium")
        with t_col1:
            selected_table = st.segmented_control(
                "SQLite Table",
                options=["quizzes", "questions", "attempts"],
                default="quizzes",
                required=True,
                key="lab_selected_table",
            )
        with t_col2:
            row_limit = st.number_input(
                "Row Limit",
                min_value=10,
                max_value=500,
                value=100,
                step=10,
                key="lab_row_limit",
            )
        with t_col3:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            st.button("Refresh View", width="stretch", key="lab_refresh_btn")

        rows = get_table_preview(selected_table, limit=int(row_limit))
        if rows:
            st.dataframe(rows, width="stretch", hide_index=True)
        else:
            st.info(f"Table `{selected_table}` currently has 0 rows.")

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    with st.container(key="bento_panel_validation_lab"):
        st.markdown("### Pydantic v2 Schema Validation Lab")
        st.caption(
            "Verify strict contract enforcement by intentionally feeding malformed payloads into `QuizPayload.model_validate()`."
        )
        v_col1, v_col2 = st.columns([1.6, 1.0], gap="medium")
        with v_col1:
            fault_case = st.selectbox(
                "Malformed Payload Scenario",
                options=list(_INVALID_VALIDATION_CASES.keys()),
                key="lab_fault_case",
            )
        with v_col2:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            test_clicked = st.button(
                "Test Pydantic Validation Failure",
                type="primary",
                width="stretch",
                key="lab_test_validation_btn",
            )

        if test_clicked:
            broken_payload = _INVALID_VALIDATION_CASES[fault_case]
            try:
                QuizPayload.model_validate(broken_payload)
                st.session_state["validation_lab_result"] = {
                    "caught": False,
                    "input": broken_payload,
                    "errors": [],
                }
            except ValidationError as exc:
                st.session_state["validation_lab_result"] = {
                    "caught": True,
                    "input": broken_payload,
                    "errors": [
                        {
                            "field_path": ".".join(str(p) for p in err.get("loc", ())) or "root",
                            "error_type": err.get("type", "value_error"),
                            "message": err.get("msg", "Validation error"),
                        }
                        for err in exc.errors()
                    ],
                }

        lab_result = st.session_state.get("validation_lab_result")
        if lab_result and lab_result["caught"]:
            err_count = len(lab_result["errors"])
            st.markdown(
                render_banner(
                    f"Caught {err_count} Pydantic v2 Validation Error(s) Safely",
                    "Malformed payload was rejected before entering UI state or quiz_app.db.",
                    tone="emerald",
                ),
                unsafe_allow_html=True,
            )
            c_bad, c_err = st.columns(2, gap="medium")
            with c_bad:
                st.markdown("**Malformed Input JSON**")
                st.json(lab_result["input"])
            with c_err:
                st.markdown("**Structured Validation Errors**")
                st.json(lab_result["errors"])


def main() -> None:
    st.set_page_config(
        page_title="QuizForge AI · Obsidian Academic",
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_custom_css()
    _init_session_state()

    runtime_cfg = get_llm_runtime_config()
    force_mock = _render_sidebar(runtime_cfg)

    with st.container(key="workspace_nav"):
        active_workspace = st.radio(
            "Workspace",
            options=WORKSPACES,
            key="active_workspace",
            horizontal=True,
            label_visibility="collapsed",
        )

    if active_workspace == WORKSPACES[0]:
        _render_generate_workspace(force_mock=force_mock)
    elif active_workspace == WORKSPACES[1]:
        _render_take_quiz_workspace()
    elif active_workspace == WORKSPACES[2]:
        _render_history_workspace()
    else:
        _render_db_validation_workspace()


if __name__ == "__main__":
    main()
