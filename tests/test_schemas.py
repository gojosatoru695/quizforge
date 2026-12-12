"""Pydantic v2 schema validation tests (`schemas.py`)."""

from __future__ import annotations

from pydantic import ValidationError
import pytest

from schemas import MCQItem, QuizPayload, QuizRequest, friendly_errors


def _sample_mcq(index: int = 1, *, correct_option: str = "A") -> dict[str, str]:
    return {
        "question_text": f"Which statement accurately explains concept number {index}?",
        "option_a": f"Accurate definition for item {index}",
        "option_b": f"Plausible distraction one for item {index}",
        "option_c": f"Plausible distraction two for item {index}",
        "option_d": f"Plausible distraction three for item {index}",
        "correct_option": correct_option,
        "explanation": f"Option {correct_option} is right because it matches concept {index} accurately.",
    }


def _sample_payload(count: int = 5, *, difficulty: str = "Easy") -> dict:
    letters = ("A", "B", "C", "D")
    return {
        "subject": "Python Basics",
        "topic": "Functions and Scope",
        "difficulty": difficulty,
        "questions": [_sample_mcq(i, correct_option=letters[(i - 1) % 4]) for i in range(1, count + 1)],
    }


def test_valid_5_and_10_question_payloads_pass() -> None:
    p5 = QuizPayload.model_validate(_sample_payload(5, difficulty="Easy"))
    p10 = QuizPayload.model_validate(_sample_payload(10, difficulty="Medium"))
    assert len(p5.questions) == 5
    assert len(p10.questions) == 10
    assert p10.difficulty == "Medium"


@pytest.mark.parametrize("bad_count", [4, 11])
def test_payload_rejects_question_counts_outside_5_to_10(bad_count: int) -> None:
    with pytest.raises(ValidationError):
        QuizPayload.model_validate(_sample_payload(bad_count))


def test_invalid_difficulty_fails_on_request_and_payload() -> None:
    with pytest.raises(ValidationError):
        QuizPayload.model_validate(_sample_payload(5, difficulty="Hard"))
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic="Lists", difficulty="Hard", num_questions=5)  # type: ignore[arg-type]


def test_correct_option_normalizes_lowercase_and_rejects_invalid() -> None:
    for raw in ("b", " B ", "b)", "B."):
        item = MCQItem.model_validate(_sample_mcq(1, correct_option=raw))
        assert item.correct_option == "B"

    with pytest.raises(ValidationError):
        MCQItem.model_validate(_sample_mcq(1, correct_option="E"))


def test_duplicate_options_fail_case_insensitive() -> None:
    item = _sample_mcq(1)
    item["option_b"] = "  accurate DEFINITION for item 1  "
    with pytest.raises(ValidationError, match="distinct"):
        MCQItem.model_validate(item)


@pytest.mark.parametrize(
    "bad_text",
    ["", "   ", "12345", "!!!???", "a", "\n\tbad"],
)
def test_request_rejects_blank_whitespace_symbols_or_control_chars(bad_text: str) -> None:
    with pytest.raises(ValidationError):
        QuizRequest(subject=bad_text, topic="Valid Topic", difficulty="Easy", num_questions=5)
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic=bad_text, difficulty="Easy", num_questions=5)


def test_payload_rejects_duplicate_question_stems() -> None:
    payload = _sample_payload(5)
    payload["questions"][1]["question_text"] = "  " + payload["questions"][0]["question_text"].upper()
    with pytest.raises(ValidationError, match="duplicates"):
        QuizPayload.model_validate(payload)


def test_friendly_errors_returns_readable_messages() -> None:
    with pytest.raises(ValidationError) as exc_info:
        QuizRequest(subject="?", topic="!", difficulty="Easy", num_questions=5)
    msgs = friendly_errors(exc_info.value)
    assert len(msgs) == 2
    assert any(msg.startswith("Subject:") for msg in msgs)
    assert any(msg.startswith("Topic:") for msg in msgs)


def test_field_length_bounds_and_non_int_num_questions_fail() -> None:
    with pytest.raises(ValidationError):
        QuizRequest(subject="S" * 61, topic="Valid Topic", difficulty="Easy", num_questions=5)
    with pytest.raises(ValidationError):
        QuizRequest(subject="Python Basics", topic="T" * 101, difficulty="Easy", num_questions=5)
    for bad_num in (4, 11, True, "5"):
        with pytest.raises(ValidationError):
            QuizRequest(subject="Python Basics", topic="Loops", difficulty="Easy", num_questions=bad_num)  # type: ignore[arg-type]

    short_q = _sample_mcq(1)
    short_q["question_text"] = "Too short"
    with pytest.raises(ValidationError):
        MCQItem.model_validate(short_q)

    long_q = _sample_mcq(1)
    long_q["question_text"] = "Q" * 401
    with pytest.raises(ValidationError):
        MCQItem.model_validate(long_q)

    empty_opt = _sample_mcq(1)
    empty_opt["option_a"] = "   "
    with pytest.raises(ValidationError):
        MCQItem.model_validate(empty_opt)

    long_opt = _sample_mcq(1)
    long_opt["option_d"] = "D" * 201
    with pytest.raises(ValidationError):
        MCQItem.model_validate(long_opt)

    short_exp = _sample_mcq(1)
    short_exp["explanation"] = "Too short exp"
    with pytest.raises(ValidationError):
        MCQItem.model_validate(short_exp)

    long_exp = _sample_mcq(1)
    long_exp["explanation"] = "E" * 501
    with pytest.raises(ValidationError):
        MCQItem.model_validate(long_exp)
