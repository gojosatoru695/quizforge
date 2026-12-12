"""Workspace 4 — Database Explorer & Interactive Pydantic/Parser Validation Lab."""

from __future__ import annotations

from datetime import datetime
import json
import sqlite3
from typing import Any

from pydantic import ValidationError
import streamlit as st

import config
import db
from llm_service import extract_json
from schemas import QuizPayload, friendly_errors
from styles import (
    render_alert,
    render_hero,
    render_kpi_card,
    render_status_pill,
)

_ER_DOT = """
digraph QuizForgeER {
  graph [bgcolor="#0B0F19", rankdir=LR, pad="0.3", nodesep="0.45", ranksep="0.7"];
  node [shape=record, style="filled,rounded", fillcolor="#111827", color="#6366F1", fontname="JetBrains Mono", fontsize="10", fontcolor="#E5E7EB"];
  edge [color="#94A3B8", fontname="JetBrains Mono", fontsize="9", fontcolor="#CBD5E1"];

  quizzes [label="{quizzes|quiz_id (PK)\\lsubject\\ltopic\\ldifficulty CHECK\\lcreated_at UTC\\l}"];
  questions [label="{questions|question_id (PK)\\lquiz_id (FK CASCADE)\\lquestion_text\\loption_a..d\\lcorrect_option CHECK\\lexplanation\\l}"];
  attempts [label="{attempts|attempt_id (PK)\\lquiz_id (FK CASCADE)\\lstudent_name\\lscore / total / unanswered\\lpercentage\\lattempted_at UTC\\l}"];
  attempt_answers [label="{attempt_answers|attempt_id (PK, FK CASCADE)\\lquestion_id (PK, FK CASCADE)\\lselected_option CHECK\\lis_correct CHECK\\l}"];
  generation_logs [label="{generation_logs|log_id (PK)\\lquiz_id (FK CASCADE)\\lmode CHECK\\lmodel_used / status\\llatency_ms / raw_json\\l}"];

  quizzes -> questions [label="1:N CASCADE"];
  quizzes -> attempts [label="1:N CASCADE"];
  quizzes -> generation_logs [label="1:N CASCADE"];
  attempts -> attempt_answers [label="1:N CASCADE"];
  questions -> attempt_answers [label="1:N CASCADE"];
}
""".strip()


def _base_valid_questions(count: int = 5) -> list[dict[str, str]]:
    letters = ("A", "B", "C", "D")
    return [
        {
            "question_text": f"Which conceptual statement accurately verifies item {i} in SQLite?",
            "option_a": f"Alpha mechanism {i}",
            "option_b": f"Beta mechanism {i}",
            "option_c": f"Gamma mechanism {i}",
            "option_d": f"Delta mechanism {i}",
            "correct_option": letters[(i - 1) % 4],
            "explanation": f"Option {letters[(i - 1) % 4]} accurately describes the mechanism for sample item {i}.",
        }
        for i in range(1, count + 1)
    ]


def _build_fault_payloads() -> dict[str, dict[str, Any]]:
    base_5 = _base_valid_questions(5)

    dup_opts = _base_valid_questions(5)
    dup_opts[0]["option_b"] = dup_opts[0]["option_a"].upper()

    bad_letter = _base_valid_questions(5)
    bad_letter[1]["correct_option"] = "E"

    missing_exp = _base_valid_questions(5)
    missing_exp[2]["explanation"] = ""

    return {
        "Duplicate options": {
            "subject": "Python Basics",
            "topic": "Validation Demo",
            "difficulty": "Easy",
            "questions": dup_opts,
        },
        'correct_option "E"': {
            "subject": "Python Basics",
            "topic": "Validation Demo",
            "difficulty": "Easy",
            "questions": bad_letter,
        },
        "Only 4 questions": {
            "subject": "SQL Fundamentals",
            "topic": "Validation Demo",
            "difficulty": "Easy",
            "questions": _base_valid_questions(4),
        },
        'Difficulty "Hard"': {
            "subject": "Data Structures",
            "topic": "Validation Demo",
            "difficulty": "Hard",
            "questions": base_5,
        },
        "Missing explanation": {
            "subject": "Operating Systems",
            "topic": "Validation Demo",
            "difficulty": "Medium",
            "questions": missing_exp,
        },
        "Empty topic": {
            "subject": "LLM Fundamentals",
            "topic": "   ",
            "difficulty": "Easy",
            "questions": base_5,
        },
    }


_GOOD_PARSER_SAMPLE = (
    "Here is the generated JSON output wrapped in prose and fences:\n"
    "```json\n"
    + json.dumps(
        {
            "subject": "Python Basics",
            "topic": "Parser Demo",
            "difficulty": "Easy",
            "questions": _base_valid_questions(5),
        },
        indent=2,
    )
    + "\n```\nHope this helps!"
)

_BROKEN_PARSER_SAMPLE = (
    "```json\n"
    '{\n'
    '  "subject": "Python Basics",\n'
    '  "topic": "Broken Output Demo",\n'
    '  "difficulty": "Hard",\n'
    '  "questions": [\n'
    '    {\n'
    '      "question_text": "Too short",\n'
    '      "option_a": "Same",\n'
    '      "option_b": "same",\n'
    '      "option_c": "Third",\n'
    '      "option_d": "Fourth",\n'
    '      "correct_option": "E",\n'
    '      "explanation": "Short"\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "```"
)


def _load_parser_sample(sample_text: str) -> None:
    st.session_state["lab_parser_input"] = sample_text


def _extract_error_rows(exc: ValidationError, raw_obj: dict[str, Any]) -> list[dict[str, str]]:
    """Build clean error table rows with field path, message, and offending value."""
    rows: list[dict[str, str]] = []
    for err in exc.errors():
        loc = err.get("loc", ())
        path = ".".join(str(part) for part in loc) or "payload"
        msg = str(err.get("msg", "Invalid value"))
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]

        offending: Any = raw_obj
        for part in loc:
            if isinstance(offending, dict) and part in offending:
                offending = offending[part]
            elif isinstance(offending, list) and isinstance(part, int) and 0 <= part < len(offending):
                offending = offending[part]
            else:
                offending = err.get("input", "<unavailable>")
                break

        if isinstance(offending, (list, dict)):
            offending_str = (
                f"list(len={len(offending)})"
                if isinstance(offending, list)
                else f"dict(keys={list(offending.keys())})"
            )
        else:
            offending_str = repr(offending)

        rows.append(
            {
                "field_path": path,
                "message": msg,
                "offending_value": offending_str,
            }
        )
    return rows


def render() -> None:
    """Render Workspace 4 (Database & Validation Lab)."""
    st.markdown(
        render_hero(
            title="Database & Validation Lab",
            subtitle="Audit live normalized SQLite tables, inspect foreign-key schemas, and verify Pydantic v2 + JSON extraction defenses.",
            eyebrow="WORKSPACE 04 · DB & VALIDATION LAB",
            pills_html=render_status_pill("PRAGMA FOREIGN_KEYS = ON", kind="valid"),
        ),
        unsafe_allow_html=True,
    )

    db_path = config.get_db_path()
    try:
        counts = db.table_counts()
    except sqlite3.Error as exc:
        st.markdown(
            render_alert("error", "Database Error", f"Could not inspect tables: {exc}"),
            unsafe_allow_html=True,
        )
        return
    if db_path.exists():
        stat = db_path.stat()
        size_label = (
            f"{stat.st_size / 1024:.1f} KB" if stat.st_size >= 1024 else f"{stat.st_size} B"
        )
        modified_label = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
    else:
        size_label = "0 B"
        modified_label = "Not created"

    with st.container(border=True):
        st.markdown("### SQLite Database Overview")
        m1, m2, m3 = st.columns([1.8, 0.8, 1.0], gap="medium")
        with m1:
            st.markdown(
                render_kpi_card("Database File", db_path.name, hint=str(db_path.resolve()), accent="indigo"),
                unsafe_allow_html=True,
            )
        with m2:
            st.markdown(
                render_kpi_card("File Size", size_label, accent="mint"),
                unsafe_allow_html=True,
            )
        with m3:
            st.markdown(
                render_kpi_card("Last Modified", modified_label, accent="slate"),
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
        c_cols = st.columns(5, gap="small")
        accents = ("indigo", "mint", "amber", "rose", "slate")
        for col, (tbl, accent) in zip(c_cols, zip(db.ALLOWED_TABLES, accents)):
            with col:
                st.markdown(
                    render_kpi_card(tbl, str(counts[tbl]), accent=accent),
                    unsafe_allow_html=True,
                )

        with st.expander("Schema Overview (Columns, Types, PK / FK / CHECK)", expanded=False):
            schema_info = db.get_schema_info()
            for tbl, info in schema_info.items():
                fk_notes = (
                    ", ".join(
                        f"{fk['from']} -> {fk['to_table']}.{fk['to_column']} ({fk['on_delete']})"
                        for fk in info["foreign_keys"]
                    )
                    or "None"
                )
                chk_notes = " | ".join(info["checks"]) or "None"
                pk_notes = ", ".join(info["primary_key"]) or "None"
                st.markdown(f"**`{tbl}`** — PK: `{pk_notes}` · FK: `{fk_notes}` · CHECK: `{chk_notes}`")
                st.dataframe(info["columns"], width="stretch", hide_index=True)

        with st.expander("Entity-Relationship Diagram (5 Tables)", expanded=False):
            try:
                st.graphviz_chart(_ER_DOT, width="stretch")
            except Exception as exc:
                st.markdown(
                    render_alert("info", "ER Diagram Unavailable", str(exc)),
                    unsafe_allow_html=True,
                )

        st.markdown("#### Live Table Preview")
        p1, p2 = st.columns([1.8, 0.8], gap="medium")
        with p1:
            selected_table = st.selectbox(
                "Inspect SQLite Table",
                options=list(db.ALLOWED_TABLES),
                key="lab_table_select",
            )
        with p2:
            row_limit = st.number_input(
                "Row Limit",
                min_value=10,
                max_value=200,
                value=50,
                step=10,
                key="lab_row_limit",
            )

        rows = db.get_table_preview(selected_table, limit=int(row_limit))
        if rows:
            st.dataframe(rows, width="stretch", hide_index=True)
        else:
            st.markdown(
                render_alert(
                    "info",
                    f"Empty Table: {selected_table}",
                    f"Table `{selected_table}` currently contains 0 rows.",
                ),
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("### Validation Lab")
        tab_fault, tab_parser = st.tabs(
            ["Test Pydantic Validation Failure", "Parser Lab (extract_json + Validate)"]
        )

        with tab_fault:
            scenarios = _build_fault_payloads()
            scenario_name = st.selectbox(
                "Malformed Payload Scenario",
                options=list(scenarios.keys()),
                key="lab_fault_scenario",
            )
            if st.button(
                "Test Pydantic Validation Failure",
                type="primary",
                key="lab_run_fault_btn",
                width="stretch",
            ):
                broken_payload = scenarios[scenario_name]
                try:
                    QuizPayload.model_validate(broken_payload)
                    st.session_state["lab_fault_outcome"] = {
                        "failed": False,
                        "payload": broken_payload,
                        "rows": [],
                    }
                except ValidationError as exc:
                    st.session_state["lab_fault_outcome"] = {
                        "failed": True,
                        "payload": broken_payload,
                        "rows": _extract_error_rows(exc, broken_payload),
                    }

            fault_out = st.session_state.get("lab_fault_outcome")
            if fault_out and fault_out["failed"]:
                violation_count = len(fault_out["rows"])
                st.markdown(
                    f'<div class="oa-pill-row" style="margin:8px 0 12px 0;">'
                    f"{render_status_pill('FAILED AS EXPECTED', kind='valid')} "
                    f"{render_status_pill(f'{violation_count} violation(s) caught', kind='error')}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                st.dataframe(fault_out["rows"], width="stretch", hide_index=True)
                with st.expander("Inspect Malformed Payload JSON", expanded=False):
                    st.code(json.dumps(fault_out["payload"], indent=2), language="json")

        with tab_parser:
            if "lab_parser_input" not in st.session_state:
                st.session_state["lab_parser_input"] = _GOOD_PARSER_SAMPLE

            s1, s2 = st.columns(2, gap="medium")
            with s1:
                st.button(
                    "Load Good Sample (Fenced JSON)",
                    key="lab_load_good_btn",
                    width="stretch",
                    on_click=_load_parser_sample,
                    args=(_GOOD_PARSER_SAMPLE,),
                )
            with s2:
                st.button(
                    "Load Broken Sample",
                    key="lab_load_broken_btn",
                    width="stretch",
                    on_click=_load_parser_sample,
                    args=(_BROKEN_PARSER_SAMPLE,),
                )

            raw_text = st.text_area(
                "Raw Model Output",
                key="lab_parser_input",
                height=210,
                placeholder="Paste raw LLM output containing markdown code fences, prose, or malformed JSON...",
            )

            if st.button(
                "Extract & Validate",
                type="primary",
                key="lab_run_parser_btn",
                width="stretch",
            ):
                try:
                    extracted = extract_json(raw_text)
                    parsed_obj = json.loads(extracted)
                    validated = QuizPayload.model_validate(parsed_obj)
                    st.session_state["lab_parser_outcome"] = {
                        "ok": True,
                        "json_str": validated.model_dump_json(indent=2),
                        "errors": [],
                    }
                except ValidationError as exc:
                    st.session_state["lab_parser_outcome"] = {
                        "ok": False,
                        "json_str": "",
                        "errors": friendly_errors(exc),
                    }
                except (json.JSONDecodeError, ValueError) as exc:
                    st.session_state["lab_parser_outcome"] = {
                        "ok": False,
                        "json_str": "",
                        "errors": [str(exc)],
                    }

            parser_out = st.session_state.get("lab_parser_outcome")
            if parser_out is not None:
                if parser_out["ok"]:
                    st.markdown(
                        f'<div class="oa-pill-row" style="margin:8px 0 12px 0;">'
                        f"{render_status_pill('EXTRACTED & VALIDATED', kind='valid')}</div>",
                        unsafe_allow_html=True,
                    )
                    st.code(parser_out["json_str"], language="json")
                else:
                    st.markdown(
                        f'<div class="oa-pill-row" style="margin:8px 0 12px 0;">'
                        f"{render_status_pill('PARSE / SCHEMA ERROR', kind='error')}</div>",
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        render_alert(
                            "error",
                            "Validation Failed",
                            " • ".join(parser_out["errors"]),
                        ),
                        unsafe_allow_html=True,
                    )
