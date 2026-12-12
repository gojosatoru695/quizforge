"""Comprehensive pytest suite covering DB integrity, Pydantic v2 contracts,
Mock & LLM services, deterministic scoring, security, and Streamlit UI states.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from typing import Any

from pydantic import ValidationError
import pytest
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db  # noqa: E402
import llm_service  # noqa: E402
from mock_bank import SUPPORTED_MOCK_SUBJECTS, generate_mock_quiz  # noqa: E402
from schemas import (  # noqa: E402
    MCQItem,
    QuizPayload,
    QuizRequest,
    evaluate_quiz_attempt,
    format_attempt_report_markdown,
    get_mastery_badge,
)
from seed_db import seed_database  # noqa: E402
import styles  # noqa: E402


def _make_valid_question(idx: int = 1, correct_option: str = "A") -> dict[str, str]:
    """Construct a valid MCQItem dictionary for schema and DB tests."""
    return {
        "question_text": f"Sample conceptual question number {idx} for verification?",
        "option_a": f"Distinct Alpha Option {idx}",
        "option_b": f"Distinct Beta Option {idx}",
        "option_c": f"Distinct Gamma Option {idx}",
        "option_d": f"Distinct Delta Option {idx}",
        "correct_option": correct_option,
        "explanation": f"Educational explanation detailing why choice {correct_option} is right for item {idx}.",
    }


def _make_valid_quiz_dict(
    count: int = 5,
    subject: str = "Python Basics",
    topic: str = "Core Semantics",
    difficulty: str = "Easy",
) -> dict[str, Any]:
    letters = ("A", "B", "C", "D")
    return {
        "subject": subject,
        "topic": topic,
        "difficulty": difficulty,
        "questions": [
            _make_valid_question(i, letters[(i - 1) % 4]) for i in range(1, count + 1)
        ],
    }


# ---------------------------------------------------------------------------
# 1. Database Integrity Tests (Isolated Temporary SQLite Database)
# ---------------------------------------------------------------------------


def test_db_schema_exact_tables_and_columns(tmp_path: Path) -> None:
    db_file = tmp_path / "isolated.db"
    db.init_db(db_file)

    conn = sqlite3.connect(str(db_file))
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {"quizzes", "questions", "attempts"}

        expected_columns = {
            "quizzes": ["quiz_id", "subject", "topic", "difficulty", "created_at"],
            "questions": [
                "question_id",
                "quiz_id",
                "question_text",
                "option_a",
                "option_b",
                "option_c",
                "option_d",
                "correct_option",
                "explanation",
            ],
            "attempts": [
                "attempt_id",
                "quiz_id",
                "student_name",
                "score",
                "total_questions",
                "percentage",
                "answers_json",
                "attempted_at",
            ],
        }
        for table_name, expected in expected_columns.items():
            cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
            assert cols == expected
    finally:
        conn.close()


def test_db_foreign_keys_and_cascade_delete(tmp_path: Path) -> None:
    db_file = tmp_path / "fk_test.db"
    db.init_db(db_file)

    # Attempting to save an attempt referencing a nonexistent quiz_id must fail.
    with pytest.raises(sqlite3.IntegrityError):
        db.save_attempt(
            quiz_id=9999,
            student_name="Test Student",
            score=3,
            total_questions=5,
            percentage=60.0,
            answers_json={"answers": []},
            db_path=db_file,
        )

    payload = QuizPayload.model_validate(_make_valid_quiz_dict(count=5))
    quiz_id = db.save_quiz(payload, db_path=db_file)
    loaded = db.get_quiz_with_questions(quiz_id, db_path=db_file)
    assert loaded is not None
    assert loaded["quiz_id"] == quiz_id
    assert len(loaded["questions"]) == 5

    attempt_id = db.save_attempt(
        quiz_id=quiz_id,
        student_name="Aarav Sharma",
        score=5,
        total_questions=5,
        percentage=100.0,
        answers_json={"answers": []},
        db_path=db_file,
    )
    assert attempt_id > 0

    # Deleting the parent quiz must cascade to questions and attempts.
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        with conn:
            conn.execute("DELETE FROM quizzes WHERE quiz_id = ?", (quiz_id,))
    finally:
        conn.close()

    assert db.get_quiz_with_questions(quiz_id, db_path=db_file) is None
    assert db.get_table_preview("questions", db_path=db_file) == []
    assert db.get_table_preview("attempts", db_path=db_file) == []


def test_db_table_preview_allowlist_blocks_injection(tmp_path: Path) -> None:
    db_file = tmp_path / "allowlist.db"
    db.init_db(db_file)
    with pytest.raises(ValueError, match="Unsupported table"):
        db.get_table_preview("quizzes; DROP TABLE quizzes;--", db_path=db_file)


# ---------------------------------------------------------------------------
# 2. Pydantic v2 Validation Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("count", [5, 10])
def test_pydantic_valid_5_and_10_question_payloads(count: int) -> None:
    payload = QuizPayload.model_validate(_make_valid_quiz_dict(count=count))
    assert len(payload.questions) == count
    assert payload.difficulty in ("Easy", "Medium")


@pytest.mark.parametrize("bad_count", [0, 4, 11, 15])
def test_pydantic_rejects_out_of_bounds_question_count(bad_count: int) -> None:
    with pytest.raises(ValidationError):
        QuizPayload.model_validate(_make_valid_quiz_dict(count=bad_count))


def test_pydantic_rejects_invalid_difficulty() -> None:
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic="Loops", difficulty="Hard", num_questions=5)  # type: ignore[arg-type]

    bad_payload = _make_valid_quiz_dict(count=5, difficulty="Hard")
    with pytest.raises(ValidationError):
        QuizPayload.model_validate(bad_payload)


def test_pydantic_correct_option_normalization_and_rejection() -> None:
    item = MCQItem.model_validate(_make_valid_question(1, correct_option=" c "))
    assert item.correct_option == "C"

    with pytest.raises(ValidationError):
        MCQItem.model_validate(_make_valid_question(1, correct_option="E"))


def test_pydantic_rejects_duplicate_options_case_insensitive() -> None:
    bad_q = _make_valid_question(1, correct_option="A")
    bad_q["option_b"] = bad_q["option_a"].upper()
    with pytest.raises(ValidationError, match="distinct"):
        MCQItem.model_validate(bad_q)


@pytest.mark.parametrize("bad_text", ["", "   ", "a", "---", "@#$!"])
def test_pydantic_rejects_blank_or_invalid_subject_and_topic(bad_text: str) -> None:
    with pytest.raises(ValidationError):
        QuizRequest(subject=bad_text, topic="Valid Topic", difficulty="Easy", num_questions=5)
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic=bad_text, difficulty="Easy", num_questions=5)


def test_pydantic_rejects_boolean_num_questions() -> None:
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic="Lists", difficulty="Easy", num_questions=True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 3. Mock Bank & LLM Service Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("subject", SUPPORTED_MOCK_SUBJECTS)
@pytest.mark.parametrize("difficulty", ["Easy", "Medium"])
@pytest.mark.parametrize("num_questions", [5, 7, 10])
def test_mock_mode_all_5_subjects_difficulties_and_counts(
    monkeypatch: pytest.MonkeyPatch,
    subject: str,
    difficulty: str,
    num_questions: int,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    req = QuizRequest(
        subject=subject,
        topic="Core University Concepts",
        difficulty=difficulty,  # type: ignore[arg-type]
        num_questions=num_questions,
    )
    payload, meta = llm_service.generate_quiz(req)

    assert meta["mode"] == "MOCK_MODE"
    assert meta["validation_status"] == "VALIDATED_MOCK"
    assert len(payload.questions) == num_questions
    # All question stems must be non-repetitive.
    stems = {q.question_text for q in payload.questions}
    assert len(stems) == num_questions


@pytest.mark.parametrize("num_questions", [5, 7, 10])
def test_mock_mode_custom_unseen_topic_generates_valid_quiz(
    monkeypatch: pytest.MonkeyPatch,
    num_questions: int,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    req = QuizRequest(
        subject="Quantum Computing",
        topic="Qubits & Entanglement",
        difficulty="Medium",
        num_questions=num_questions,
    )
    payload, meta = llm_service.generate_quiz(req, force_mock=True)

    assert meta["mode"] == "MOCK_MODE"
    assert payload.subject == "Quantum Computing"
    assert payload.topic == "Qubits & Entanglement"
    assert len(payload.questions) == num_questions


def _fake_openai_client(responses: list[str]) -> Any:
    """Build a lightweight stub matching `client.chat.completions.create(...)`."""
    call_state = {"idx": 0}

    def _create(**_kwargs: Any) -> Any:
        i = min(call_state["idx"], len(responses) - 1)
        call_state["idx"] += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=responses[i]))]
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))


def test_live_llm_strips_markdown_fences_and_repairs_on_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-dummy-key-12345678")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")

    valid_json = json.dumps(_make_valid_quiz_dict(count=5, subject="SQL Fundamentals"))
    fenced_valid = f"Here is your quiz:\n```json\n{valid_json}\n```"

    client_fenced = _fake_openai_client([fenced_valid])
    req = QuizRequest(
        subject="SQL Fundamentals",
        topic="Relational Joins",
        difficulty="Easy",
        num_questions=5,
    )
    payload, meta = llm_service.generate_quiz(req, client=client_fenced)
    assert meta["mode"] == "LIVE_LLM"
    assert meta["validation_status"] == "VALIDATED"
    assert len(payload.questions) == 5

    # First response broken JSON -> second retry valid -> REPAIRED_ON_RETRY
    client_retry = _fake_openai_client(["{not valid json at all", valid_json])
    repaired_payload, repaired_meta = llm_service.generate_quiz(req, client=client_retry)
    assert repaired_meta["mode"] == "LIVE_LLM"
    assert repaired_meta["validation_status"] == "REPAIRED_ON_RETRY"
    assert repaired_meta["attempts_used"] == 2
    assert len(repaired_payload.questions) == 5


def test_live_llm_persistent_malformed_json_raises_clean_error_and_redacts_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_token = "sk-supersecretkey999999"
    monkeypatch.setenv("LLM_API_KEY", secret_token)
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")

    bad_payload = json.dumps({"subject": "Python", "questions": []})
    client_bad = _fake_openai_client([f"broken {secret_token}", bad_payload])
    req = QuizRequest(
        subject="Python Basics",
        topic="Exceptions",
        difficulty="Easy",
        num_questions=5,
    )
    with pytest.raises(llm_service.LLMGenerationError) as exc_info:
        llm_service.generate_quiz(req, client=client_bad)

    assert exc_info.value.can_fallback_to_mock is True
    assert secret_token not in str(exc_info.value)


# ---------------------------------------------------------------------------
# 4. Scoring, Persistence & Export Tests
# ---------------------------------------------------------------------------


def test_scoring_100_partial_and_0_percent_with_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "scoring.db"
    payload = generate_mock_quiz(
        QuizRequest(
            subject="Data Structures",
            topic="Stacks & Queues",
            difficulty="Medium",
            num_questions=6,
        )
    )
    quiz_id = db.save_quiz(payload, db_path=db_file)
    quiz_data = db.get_quiz_with_questions(quiz_id, db_path=db_file)
    assert quiz_data is not None
    questions = quiz_data["questions"]

    def _wrong_for(letter: str) -> str:
        return "B" if letter != "B" else "A"

    # 100% score (6/6 -> Mastery)
    perfect_map = {q["question_id"]: q["correct_option"] for q in questions}
    ev_100 = evaluate_quiz_attempt(questions, perfect_map)
    assert (ev_100.score, ev_100.percentage, ev_100.mastery_badge) == (6, 100.0, "Mastery")
    assert (ev_100.correct_count, ev_100.incorrect_count, ev_100.unanswered_count) == (6, 0, 0)

    # Partial score (5/6 = 83.3% -> Proficient, plus test 3/6 with 1 unanswered)
    partial_map: dict[int, str | None] = {}
    for idx, q in enumerate(questions):
        qid = q["question_id"]
        if idx < 4:
            partial_map[qid] = q["correct_option"]
        elif idx == 4:
            partial_map[qid] = _wrong_for(q["correct_option"])
        else:
            partial_map[qid] = None
    ev_partial = evaluate_quiz_attempt(questions, partial_map)
    assert ev_partial.score == 4
    assert ev_partial.percentage == 66.7
    assert ev_partial.mastery_badge == "Proficient"
    assert (ev_partial.correct_count, ev_partial.incorrect_count, ev_partial.unanswered_count) == (
        4,
        1,
        1,
    )

    # 0% score (all wrong -> Needs Revision)
    zero_map = {q["question_id"]: _wrong_for(q["correct_option"]) for q in questions}
    ev_0 = evaluate_quiz_attempt(questions, zero_map)
    assert (ev_0.score, ev_0.percentage, ev_0.mastery_badge) == (0, 0.0, "Needs Revision")
    assert (ev_0.correct_count, ev_0.incorrect_count, ev_0.unanswered_count) == (0, 6, 0)

    # Persist partial attempt & verify detailed retrieval + Markdown export
    attempt_id = db.save_attempt(
        quiz_id=quiz_id,
        student_name="Meera Nair",
        score=ev_partial.score,
        total_questions=ev_partial.total_questions,
        percentage=ev_partial.percentage,
        answers_json={
            "runner_mode": "Focus Mode",
            "answers": [a.model_dump() for a in ev_partial.answers],
        },
        db_path=db_file,
    )
    details = db.get_attempt_details(attempt_id, db_path=db_file)
    assert details is not None
    assert details["student_name"] == "Meera Nair"
    assert details["percentage"] == 66.7
    assert len(details["review_items"]) == 6
    assert all(len(item["explanation"]) >= 15 for item in details["review_items"])

    md_report = format_attempt_report_markdown(details)
    assert "Meera Nair" in md_report
    assert "66.7%" in md_report
    assert "[UNANSWERED]" in md_report
    assert "[INCORRECT]" in md_report

    assert get_mastery_badge(85.0) == "Mastery"
    assert get_mastery_badge(65.0) == "Proficient"
    assert get_mastery_badge(64.9) == "Needs Revision"


def test_seed_database_idempotency(tmp_path: Path) -> None:
    db_file = tmp_path / "seed_idem.db"
    first = seed_database(db_path=db_file)
    assert first["quizzes_inserted"] == 10
    assert first["attempts_inserted"] == 3
    assert first["total_quizzes"] == 10
    assert first["total_questions"] == 55
    assert first["total_attempts"] == 3

    second = seed_database(db_path=db_file)
    assert second["quizzes_inserted"] == 0
    assert second["attempts_inserted"] == 0
    assert second["total_attempts"] == 3


# ---------------------------------------------------------------------------
# 5. Streamlit Session State, Empty DB & XSS Safety Tests
# ---------------------------------------------------------------------------


def test_app_empty_db_states_and_sidebar_seeding(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    empty_db = tmp_path / "empty_ui.db"
    monkeypatch.setenv("QUIZ_DB_PATH", str(empty_db))
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # Workspace 2 empty state before seeding
    at.radio(key="active_workspace").set_value("2 · Take Quiz").run()
    assert not at.exception
    assert any("No Quizzes Available Yet" in m.value for m in at.markdown)

    # Workspace 3 empty state before seeding
    at.radio(key="active_workspace").set_value("3 · History & Review").run()
    assert not at.exception
    assert any("No Attempts Recorded Yet" in m.value for m in at.markdown)

    # Workspace 4 empty state before seeding
    at.radio(key="active_workspace").set_value("4 · DB & Validation Lab").run()
    assert not at.exception

    # Click Seed Sample Data in sidebar -> populates immediately
    at.button(key="sidebar_seed_btn").click().run()
    assert not at.exception
    stats = db.get_dashboard_stats(db_path=empty_db)
    assert stats["total_quizzes"] == 10
    assert stats["total_attempts"] == 3


def test_app_focus_mode_radio_retention_and_quiz_switching(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    test_db = tmp_path / "ui_state.db"
    seed_database(db_path=test_db)
    monkeypatch.setenv("QUIZ_DB_PATH", str(test_db))
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()

    # Switch to Workspace 2 (Focus Mode)
    at.radio(key="active_workspace").set_value("2 · Take Quiz").run()
    assert not at.exception

    first_quiz_id = int(at.session_state["arena_quiz_id"])
    questions = db.get_quiz_with_questions(first_quiz_id, db_path=test_db)["questions"]
    qid_1 = int(questions[0]["question_id"])
    qid_2 = int(questions[1]["question_id"])

    # Answer Q1 -> Next -> Answer Q2 -> Previous -> Q1 choice must remain intact
    at.radio(key=f"arena_radio_{qid_1}").set_value("C").run()
    at.button(key="arena_next_btn").click().run()
    assert at.session_state["arena_q_index"] == 1
    at.radio(key=f"arena_radio_{qid_2}").set_value("D").run()
    at.button(key="arena_prev_btn").click().run()
    assert at.session_state["arena_q_index"] == 0
    assert at.radio(key=f"arena_radio_{qid_1}").value == "C"
    assert at.session_state["arena_answers"][qid_2] == "D"

    # Switch to another quiz in dropdown -> previous answers & index must reset cleanly
    all_quizzes = db.get_all_quizzes(db_path=test_db)
    other_quiz_id = next(q["quiz_id"] for q in all_quizzes if q["quiz_id"] != first_quiz_id)
    at.selectbox(key="arena_quiz_id").set_value(other_quiz_id).run()
    assert not at.exception
    assert at.session_state["arena_answers"] == {}
    assert at.session_state["arena_q_index"] == 0


def test_styles_html_escapes_untrusted_text() -> None:
    xss_payload = '<script>alert("xss")</script>'
    hero_html = styles.render_hero(xss_payload, xss_payload)
    card_html = styles.render_question_card(
        1,
        5,
        xss_payload,
        options={"A": xss_payload, "B": "B", "C": "C", "D": "D"},
        show_answer_key=True,
        correct_option="A",
        explanation=xss_payload,
    )
    assert "<script>" not in hero_html
    assert "<script>" not in card_html
    assert "&lt;script&gt;" in hero_html
    assert "&lt;script&gt;" in card_html
