"""Topic-aware Mock Mode quiz generator backed by curated JSON banks.

Resolves subjects via exact match, alias lookup, or `difflib` fuzzy matching;
ranks difficulty-matched items by stemmed keyword overlap against tags and
question text; shuffles options with a seedable RNG while remapping
`correct_option`; and provides a 10+ template fallback for unseen subjects.
"""

from __future__ import annotations

import difflib
import json
from pathlib import Path
import random
import re
from typing import Any

from schemas import MCQItem, QuizPayload, QuizRequest

_DATA_DIR = Path(__file__).resolve().parent / "data" / "mock_bank"

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "of",
        "on",
        "or",
        "the",
        "to",
        "vs",
        "with",
    }
)


def _normalize_label(value: str) -> str:
    return " ".join(value.strip().lower().split())


def _stem_token(word: str) -> str:
    """Apply lightweight suffix stripping so plurals/inflections match base tags."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("sses"):
        return w[:-2]
    if len(w) > 4 and w.endswith(("ches", "shes", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    return w


def _tokenize(text: str) -> set[str]:
    """Extract normalized raw and stemmed keywords from text."""
    raw_words = [
        w
        for w in re.findall(r"[a-z0-9]+", text.lower())
        if len(w) >= 2 and w not in _STOPWORDS
    ]
    tokens: set[str] = set()
    for word in raw_words:
        tokens.add(word)
        tokens.add(_stem_token(word))
    return tokens


def _load_banks() -> list[dict[str, Any]]:
    """Load all subject JSON banks from `data/mock_bank/`."""
    if not _DATA_DIR.exists():
        return []
    banks: list[dict[str, Any]] = []
    for json_path in sorted(_DATA_DIR.glob("*.json")):
        banks.append(json.loads(json_path.read_text(encoding="utf-8")))
    return banks


def resolve_subject_bank(subject: str) -> dict[str, Any] | None:
    """Resolve user subject text via exact -> alias -> difflib fuzzy match."""
    banks = _load_banks()
    if not banks:
        return None

    target = _normalize_label(subject)
    alias_to_bank: dict[str, dict[str, Any]] = {}

    for bank in banks:
        canon = _normalize_label(str(bank["subject"]))
        alias_to_bank[canon] = bank
        if target == canon:
            return bank

    for bank in banks:
        for alias in bank.get("aliases", []):
            norm_alias = _normalize_label(str(alias))
            alias_to_bank[norm_alias] = bank
            if target == norm_alias:
                return bank

    close = difflib.get_close_matches(target, list(alias_to_bank.keys()), n=1, cutoff=0.6)
    if close:
        return alias_to_bank[close[0]]
    return None


def _shuffle_item_options(raw_item: dict[str, Any], rng: random.Random) -> dict[str, str]:
    """Shuffle an MCQ's four options deterministically and remap `correct_option`."""
    letters = ("A", "B", "C", "D")
    orig_correct = str(raw_item["correct_option"]).strip().upper()
    pairs = [
        (letter, str(raw_item[f"option_{letter.lower()}"]))
        for letter in letters
    ]
    correct_text = dict(pairs)[orig_correct]

    shuffled_texts = [text for _, text in pairs]
    rng.shuffle(shuffled_texts)

    new_correct = "A"
    for idx, text in enumerate(shuffled_texts):
        if text == correct_text:
            new_correct = letters[idx]
            break

    return {
        "question_text": str(raw_item["question_text"]),
        "option_a": shuffled_texts[0],
        "option_b": shuffled_texts[1],
        "option_c": shuffled_texts[2],
        "option_d": shuffled_texts[3],
        "correct_option": new_correct,
        "explanation": str(raw_item["explanation"]),
    }


def _score_topic_relevance(item: dict[str, Any], topic_tokens: set[str]) -> tuple[int, int]:
    """Return `(tag_overlap_score, body_overlap_score)` for topic ranking."""
    if not topic_tokens:
        return (0, 0)

    tag_tokens: set[str] = set()
    for tag in item.get("tags", []):
        tag_tokens.update(_tokenize(str(tag)))

    body_tokens = _tokenize(
        f"{item.get('question_text', '')} {item.get('explanation', '')}"
    )
    tag_hits = len(topic_tokens & tag_tokens)
    body_hits = len(topic_tokens & body_tokens)
    return (tag_hits, body_hits)


def _generate_template_questions(
    request: QuizRequest,
    rng: random.Random,
) -> list[dict[str, str]]:
    """Build 5-10 distinct parameterised MCQs for subjects outside the curated bank."""
    subj = request.subject
    topic = request.topic

    easy_templates: list[tuple[str, tuple[str, str, str, str], str]] = [
        (
            f"In {subj}, what is the core purpose of studying {topic}?",
            (
                f"To establish well-defined principles and predictable behavior for {topic}",
                f"To eliminate all modular boundaries in {subj}",
                f"To replace empirical validation with unverified guesses",
                f"To bypass standard definitions across {subj}",
            ),
            f"Foundational study of {topic} equips students in {subj} with reliable rules and mental models.",
        ),
        (
            f"Which habit best builds introductory fluency in {topic} within {subj}?",
            (
                f"Tracing worked examples of {topic} step by step and verifying outcomes",
                f"Memorizing labels while skipping underlying definitions",
                f"Ignoring boundary inputs during initial practice",
                f"Avoiding feedback on missed exercises",
            ),
            f"Step-by-step example tracing links core {topic} definitions to observable results in {subj}.",
        ),
        (
            f"Before applying {topic} to a {subj} problem, what should you verify first?",
            (
                f"That the problem satisfies the baseline assumptions and preconditions of {topic}",
                f"That all error checks are disabled beforehand",
                f"That unrelated topics are merged into one step",
                f"That no test cases are written prior to completion",
            ),
            f"Every foundational rule in {topic} holds only when its core preconditions are satisfied.",
        ),
        (
            f"Which mistake most commonly affects beginners learning {topic} in {subj}?",
            (
                f"Confusing surface terminology with the underlying mechanism of {topic}",
                f"Checking inputs against expected invariants",
                f"Writing concise notes explaining each step",
                f"Testing small, clear baseline cases first",
            ),
            f"Beginners often confuse vocabulary around {topic} with how the mechanism actually behaves in {subj}.",
        ),
        (
            f"What characterizes a clean, accurate explanation of a {topic} answer in {subj}?",
            (
                f"Connecting the defining rule of {topic} directly to why distractors fail",
                f"Repeating the question stem word for word",
                f"Using vague analogies unrelated to {subj}",
                f"Omitting the cause-and-effect link completely",
            ),
            f"Rigorous academic explanations ground the answer in core {topic} principles and rule out misconceptions.",
        ),
        (
            f"Why is standard terminology important when discussing {topic} in {subj}?",
            (
                f"Precise terms prevent ambiguity when collaborating or reviewing {topic} work",
                f"Terminology eliminates the need for problem solving",
                f"Shared terms make testing unnecessary",
                f"Vocabulary replaces quantitative evaluation",
            ),
            f"Consistent terminology in {subj} lets instructors and students reason accurately about {topic}.",
        ),
        (
            f"In an introductory {subj} assignment on {topic}, why test edge cases alongside typical inputs?",
            (
                f"Edge cases expose boundary assumptions where naive {topic} reasoning breaks",
                f"Edge cases always produce identical outputs to average inputs",
                f"Typical inputs cannot reveal any conceptual gaps",
                f"Edge cases bypass all preconditions of {subj}",
            ),
            f"Testing boundary conditions verifies genuine mastery of {topic} beyond happy-path examples.",
        ),
        (
            f"How does breaking a {topic} problem in {subj} into smaller sub-steps help learners?",
            (
                f"It isolates each invariant so errors in {topic} are easy to spot and verify",
                f"It hides intermediate state transitions from inspection",
                f"It forces every sub-step to violate modularity",
                f"It doubles the number of unrelated assumptions",
            ),
            f"Decomposition makes state transitions in {topic} transparent and simpler to validate.",
        ),
        (
            f"Which outcome indicates true foundational understanding of {topic} in {subj}?",
            (
                f"Being able to predict and justify outputs on unseen {topic} examples",
                f"Recognizing only one memorized textbook sentence",
                f"Skipping verification steps when results look plausible",
                f"Avoiding explanations of incorrect options",
            ),
            f"Predictive reasoning on novel examples demonstrates conceptual grasp of {topic} rather than rote recall.",
        ),
        (
            f"After missing a question on {topic} in {subj}, what study action yields the fastest improvement?",
            (
                f"Reviewing the rationale to pinpoint the faulty assumption and re-testing {topic}",
                f"Ignoring incorrect items and moving on immediately",
                f"Deleting attempt records so mistakes are hidden",
                f"Guessing randomly on subsequent attempts",
            ),
            f"Inspecting explanations directly repairs specific misconceptions in {topic}.",
        ),
    ]

    medium_templates: list[tuple[str, tuple[str, str, str, str], str]] = [
        (
            f"In an applied {subj} scenario involving {topic}, what causes two superficially similar solutions to diverge in behavior?",
            (
                f"Subtle differences in boundary handling, resource constraints, or invariant guarantees under {topic}",
                f"Using longer descriptive names for variables and headings",
                f"Executing the same valid steps in identical environments",
                f"Documenting preconditions clearly prior to execution",
            ),
            f"At intermediate {subj} levels, subtle boundary and invariant differences drive real-world divergences in {topic}.",
        ),
        (
            f"When diagnosing an unexpected failure in a {subj} workflow built around {topic}, which step is most effective?",
            (
                f"Isolate a minimal reproducible example and trace each {topic} state transition against invariants",
                f"Modify multiple unrelated components simultaneously without logging",
                f"Suppress validation errors until symptoms vanish",
                f"Rely on intuition without inspecting intermediate state",
            ),
            f"Minimal reproduction and step-by-step invariant checks isolate root causes in {topic} reliably.",
        ),
        (
            f"When choosing between two valid designs for {topic} in {subj}, what trade-off analysis is most rigorous?",
            (
                f"Comparing correctness guarantees, scalability, and operational complexity under realistic constraints",
                f"Picking whichever design omits error handling completely",
                f"Optimizing solely for initial typing speed at the cost of correctness",
                f"Assuming worst-case inputs will never occur in practice",
            ),
            f"Engineering evaluation in {subj} weighs correctness first alongside complexity and maintainability for {topic}.",
        ),
        (
            f"Why can an approach to {topic} succeed on small classroom inputs yet fail in a larger {subj} system?",
            (
                f"Hidden scaling bottlenecks, state contention, or violated assumptions emerge at larger scale",
                f"Correct invariants stop holding automatically after 100 items",
                f"Larger systems never require input validation",
                f"Small examples always test worst-case distributions",
            ),
            f"Non-linear growth or unexamined resource assumptions frequently surface only under scale in {topic}.",
        ),
        (
            f"In a peer review of a {subj} solution using {topic}, what signals a fragile implementation?",
            (
                f"Implicit assumptions about input shape paired with missing error or boundary checks",
                f"Explicit input validation and concise unit tests",
                f"Clear separation between domain rules and presentation",
                f"Deterministic behavior under repeated runs",
            ),
            f"Unchecked assumptions about untrusted inputs are a primary reliability risk when applying {topic}.",
        ),
        (
            f"What happens when a {subj} component tightly couples {topic} logic directly into presentation code?",
            (
                f"Independent testing becomes difficult and UI changes risk breaking core {topic} invariants",
                f"Unit tests automatically run faster without fixtures",
                f"Data validation becomes strictly guaranteed without schemas",
                f"State transitions become completely immutable",
            ),
            f"Decoupling domain logic for {topic} from UI layers keeps {subj} modules testable and maintainable.",
        ),
        (
            f"Which diagnostic signal suggests a conceptual misconception rather than a simple typo in {topic} ({subj})?",
            (
                f"Consistently predicting the wrong directional effect when a core {topic} parameter varies",
                f"A single misspelled identifier caught immediately by syntax checks",
                f"Inconsistent spacing inside comments",
                f"Using descriptive helper function names",
            ),
            f"Systematic directional errors across varying inputs reveal flawed mental models of {topic}.",
        ),
        (
            f"Why should untrusted external inputs entering a {topic} workflow in {subj} always be validated at the boundary?",
            (
                f"Boundary validation rejects malformed values early before corrupt state spreads downstream",
                f"Validation turns invalid inputs into valid business rules automatically",
                f"Downstream persistence layers never encounter bad types if UI labels exist",
                f"Boundary checks eliminate the need for automated tests",
            ),
            f"Validating at system boundaries contains malformed data and provides clear diagnostics around {topic}.",
        ),
        (
            f"How does adding deterministic regression tests strengthen a {subj} implementation of {topic}?",
            (
                f"It locks down edge-case invariants so future refactors cannot silently break {topic}",
                f"It removes the need to handle runtime exceptions",
                f"It prevents anyone from reading source documentation",
                f"It forces all outputs to remain static constants",
            ),
            f"Automated regression tests verify that {topic} invariants persist across iterative changes.",
        ),
        (
            f"When an optimization for {topic} in {subj} adds significant complexity, what justifies adopting it?",
            (
                f"Measured evidence that the optimization solves a real bottleneck while preserving {topic} correctness",
                f"Speculation without profiling or test coverage",
                f"Desire to make the implementation harder to audit",
                f"Eliminating schema validation checks to save lines of code",
            ),
            f"Complexity in {subj} systems should be justified by verified bottlenecks rather than premature guesswork.",
        ),
    ]

    pool = easy_templates if request.difficulty == "Easy" else medium_templates
    indices = list(range(len(pool)))
    rng.shuffle(indices)

    items: list[dict[str, str]] = []
    for idx in indices[: request.num_questions]:
        q_text, opts, explanation = pool[idx]
        raw_item = {
            "question_text": q_text,
            "option_a": opts[0],
            "option_b": opts[1],
            "option_c": opts[2],
            "option_d": opts[3],
            "correct_option": "A",
            "explanation": explanation,
        }
        items.append(_shuffle_item_options(raw_item, rng))
    return items


def generate_mock_quiz(
    request: QuizRequest,
    seed: int | None = None,
) -> tuple[QuizPayload, str]:
    """Generate a validated Mock Mode quiz and return `(QuizPayload, notice)`."""
    rng = random.Random(seed)
    bank = resolve_subject_bank(request.subject)

    if bank is None:
        items = _generate_template_questions(request, rng)
        payload = QuizPayload.model_validate(
            {
                "subject": request.subject,
                "topic": request.topic,
                "difficulty": request.difficulty,
                "questions": items,
            }
        )
        notice = (
            f"No curated bank for '{request.subject}' — showing generic template questions; "
            "add an API key for real content."
        )
        return payload, notice

    canonical_subject = str(bank["subject"])
    pool = list(bank[request.difficulty])
    topic_tokens = _tokenize(request.topic)

    scored: list[tuple[int, int, float, dict[str, Any]]] = []
    for item in pool:
        tag_hits, body_hits = _score_topic_relevance(item, topic_tokens)
        scored.append((tag_hits, body_hits, rng.random(), item))

    # Rank strictly by tag relevance first, then text overlap, with seeded random tie-break.
    scored.sort(key=lambda entry: (entry[0], entry[1], entry[2]), reverse=True)
    chosen = scored[: request.num_questions]
    matched_count = sum(1 for tag_hits, body_hits, _, _ in chosen if (tag_hits + body_hits) > 0)

    shuffled_questions = [_shuffle_item_options(entry[3], rng) for entry in chosen]
    # Validate each item explicitly via MCQItem + QuizPayload contract.
    validated_items = [MCQItem.model_validate(item) for item in shuffled_questions]

    payload = QuizPayload(
        subject=request.subject,
        topic=request.topic,
        difficulty=request.difficulty,
        questions=validated_items,
    )

    if matched_count == request.num_questions:
        notice = (
            f"{matched_count} of {request.num_questions} questions matched '{request.topic}' "
            f"in {canonical_subject}."
        )
    elif matched_count > 0:
        notice = (
            f"{matched_count} of {request.num_questions} questions matched '{request.topic}'; "
            f"the rest are general {canonical_subject} questions."
        )
    else:
        notice = (
            f"0 of {request.num_questions} questions matched '{request.topic}'; "
            f"showing general {canonical_subject} questions."
        )
    return payload, notice
