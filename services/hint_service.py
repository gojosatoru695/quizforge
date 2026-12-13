"""Progressive 3-Rung Hint Ladder, Anti-Leak Verification, Safe Replacement & Session Timing."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import json
from pathlib import Path
import re
import time
from typing import Any

from pydantic import ValidationError

import config
import db
import llm_service
from schemas import HintResult, OptionLetter
from services.evidence_service import normalize_quote_text
from services.retrieval_service import retrieve_chunks

ClockFn = Callable[[], float]
HintAuditorFn = Callable[[HintResult, Mapping[str, Any]], tuple[bool, str]]

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by", "can",
        "could", "did", "do", "does", "for", "from", "had", "has", "have", "how", "in",
        "into", "is", "it", "its", "may", "might", "more", "most", "no", "not", "of",
        "on", "only", "or", "other", "that", "the", "their", "them", "then", "there",
        "these", "they", "this", "those", "to", "under", "was", "were", "what", "when",
        "where", "which", "while", "who", "why", "will", "with", "without", "would",
        "using", "used", "between", "following", "statement", "option", "true", "false",
    }
)


def _content_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]{3,}", text.lower()) if tok not in _STOPWORDS}


def _extract_candidate_sentences(chunk_text: str) -> list[str]:
    raw_segs = re.split(r"(?<=[.!?])\s+|\n+", str(chunk_text or ""))
    out: list[str] = []
    for seg in raw_segs:
        clean = " ".join(seg.strip().split())
        if clean.startswith("#") or len(clean) < 20:
            continue
        out.append(clean[:340])
    if not out and chunk_text.strip():
        out.append(" ".join(chunk_text.strip().split())[:340])
    return out


# ---------------------------------------------------------------------------
# Evidence Grounding Resolver (Linked Question Evidence -> Course Brain Retrieval)
# ---------------------------------------------------------------------------


def resolve_question_grounding_chunks(
    question: Mapping[str, Any],
    *,
    subject: str,
    topic: str = "",
    force_offline_embeddings: bool = True,
    embedding_client: Any | None = None,
    db_path: str | Path | None = None,
) -> tuple[dict[int, dict[str, Any]], bool]:
    """Return `(valid_chunks_by_id, used_linked_evidence)`. Never fabricates passages."""
    qid_raw = question.get("question_id")
    if qid_raw is not None:
        linked = db.get_question_evidence_details(int(qid_raw), db_path=db_path)
        if linked:
            chunks: dict[int, dict[str, Any]] = {}
            for row in linked:
                cid = int(row["chunk_id"])
                chunks[cid] = {
                    "chunk_id": cid,
                    "content": str(row.get("chunk_content") or ""),
                    "evidence_quote": str(row.get("evidence_quote") or ""),
                    "original_filename": str(row.get("original_filename") or "Course Notes"),
                    "source_locator": str(row.get("receipt_locator") or row.get("source_locator") or ""),
                    "section_title": str(row.get("section_title") or ""),
                }
            return chunks, True

    q_text = str(question.get("question_text") or "")
    q_tokens = _content_tokens(f"{subject} {topic} {q_text}")
    query = f"{subject} {topic} {q_text}".strip()

    # Check subject-scoped Course Brain first, then broader Course Brain strictly with lexical check
    hits = retrieve_chunks(
        query,
        subject=subject or None,
        top_k=4,
        force_offline=force_offline_embeddings,
        embedding_client=embedding_client,
        db_path=db_path,
    ).hits
    if not hits:
        hits = retrieve_chunks(
            query,
            subject=None,
            top_k=4,
            force_offline=force_offline_embeddings,
            embedding_client=embedding_client,
            db_path=db_path,
        ).hits

    reliable: dict[int, dict[str, Any]] = {}
    q_only_tokens = _content_tokens(f"{topic} {q_text}")
    subj_tokens = _content_tokens(subject)
    for h in hits:
        h_tokens = _content_tokens(f"{h.section_title or ''} {h.content}")
        h_subj = str(h.subject or "").strip().lower()
        subj_ok = (not subject.strip()) or (h_subj == subject.strip().lower()) or bool(subj_tokens & h_tokens)
        overlap_cnt = len(q_only_tokens & h_tokens) if q_only_tokens else len(q_tokens & h_tokens)
        if subj_ok and overlap_cnt >= 1 and h.fusion_score > 0:
            reliable[int(h.chunk_id)] = {
                "chunk_id": int(h.chunk_id),
                "content": str(h.content),
                "evidence_quote": "",
                "original_filename": str(h.original_filename),
                "source_locator": str(h.source_locator),
                "section_title": str(h.section_title or ""),
            }
    return reliable, False


# ---------------------------------------------------------------------------
# Rung 2 Passage Selection & Decisive Term Masking
# ---------------------------------------------------------------------------


def select_best_excerpt(chunk: Mapping[str, Any], question_text: str) -> str:
    """Pick the single best verbatim excerpt from `chunk` without mutating characters."""
    raw_content = str(chunk.get("content") or "")
    pref_quote = " ".join(str(chunk.get("evidence_quote") or "").split())
    if pref_quote and len(pref_quote) >= 24 and normalize_quote_text(pref_quote) in normalize_quote_text(raw_content):
        return pref_quote[:340]

    q_toks = _content_tokens(question_text)
    sentences = _extract_candidate_sentences(raw_content)
    if not sentences:
        return " ".join(raw_content.split())[:340]

    scored = sorted(
        sentences,
        key=lambda s: (len(q_toks & _content_tokens(s)), len(s)),
        reverse=True,
    )
    return scored[0]


def mask_decisive_terms_in_passage(
    raw_excerpt: str,
    *,
    question_text: str,
    correct_text: str,
) -> tuple[str, int]:
    """Replace decisive answer terms verbatim inside `raw_excerpt` with `[_____]`.

    Returns `(masked_passage, mask_count)`. Only answer-bearing terms are masked
    while preserving verbatim source text structure.
    """
    masked = raw_excerpt
    mask_token = "[_____]"
    replacements = 0

    clean_ans = " ".join(correct_text.strip().split())
    # If the answer option is nearly the entire passage itself, never mask the full phrase
    # (which would erase the passage); instead mask 2-3 decisive answer keywords inside it.
    if 4 <= len(clean_ans) < max(24, int(len(raw_excerpt) * 0.60)):
        pat_full = re.compile(rf"(?<!\w){re.escape(clean_ans)}(?!\w)", flags=re.IGNORECASE)
        masked, cnt = pat_full.subn(mask_token, masked, count=2)
        replacements += cnt

    q_toks = _content_tokens(question_text)
    ans_toks = sorted(
        [t for t in _content_tokens(clean_ans) if t not in q_toks and len(t) >= 4],
        key=len,
        reverse=True,
    )
    if not ans_toks:
        ans_toks = sorted(
            [t for t in _content_tokens(clean_ans) if len(t) >= 4],
            key=len,
            reverse=True,
        )
    for tok in ans_toks[:3]:
        if replacements >= 3:
            break
        pat_tok = re.compile(rf"\b{re.escape(tok)}\w*\b", flags=re.IGNORECASE)
        candidate_masked, cnt = pat_tok.subn(mask_token, masked, count=1)
        # Keep sufficient non-mask context around blanks
        if cnt > 0 and len(candidate_masked.replace(mask_token, "").strip()) >= 18:
            masked = candidate_masked
            replacements += cnt

    # If the answer uses paraphrased words not verbatim in `raw_excerpt`, mask a
    # single decisive late content term (never in `question_text`) so the clue stays masked.
    if replacements == 0:
        words = list(re.finditer(r"\b[A-Za-z][A-Za-z0-9_-]{4,}\b", raw_excerpt))
        late_candidates = [
            m for m in words[len(words) // 2 :]
            if m.group(0).lower() not in _STOPWORDS and m.group(0).lower() not in q_toks
        ]
        if not late_candidates:
            late_candidates = [
                m for m in words
                if m.group(0).lower() not in _STOPWORDS and m.group(0).lower() not in q_toks
            ]
        if late_candidates:
            pick = late_candidates[-1]
            masked = raw_excerpt[: pick.start()] + mask_token + raw_excerpt[pick.end() :]
            replacements = 1

    # Collapse adjacent duplicate masks neatly into single [_____]
    masked = re.sub(r"(\[_____\]\s*){2,}", f"{mask_token} ", masked).strip()
    return masked, masked.count(mask_token)


def verify_rung2_masked_passage(
    masked_passage: str,
    raw_excerpt: str,
    chunk_content: str,
    correct_text: str,
) -> tuple[bool, str]:
    """Verify Rung 2 comes verbatim from `chunk_content`, uses `[_____]`, and masks the key."""
    if not raw_excerpt or normalize_quote_text(raw_excerpt) not in normalize_quote_text(chunk_content):
        return False, "Source passage does not match stored course chunk text."
    mask_tok = "[_____]"
    cnt = masked_passage.count(mask_tok)
    if cnt < 1:
        return False, "Rung 2 source passage must mask the decisive term with `[_____]`."
    segments = [seg.strip() for seg in masked_passage.split(mask_tok) if len(seg.strip()) >= 4]
    if not segments:
        return False, "Rung 2 masked too much of the source passage."
    norm_raw = normalize_quote_text(raw_excerpt)
    cursor = 0
    for seg in segments:
        n_seg = normalize_quote_text(seg)
        pos = norm_raw.find(n_seg, cursor)
        if pos == -1:
            return False, "Unmasked fragments do not match the cited source excerpt cleanly."
        cursor = pos + len(n_seg)
    norm_ans = normalize_quote_text(correct_text)
    if len(norm_ans) >= 5 and norm_ans in normalize_quote_text(masked_passage):
        return False, "Masked source passage still contains the full correct answer text."
    return True, ""


# ---------------------------------------------------------------------------
# Deterministic Anti-Leak & Grounding Verification (Requirement B)
# ---------------------------------------------------------------------------


def _contains_letter_spoiler(text: str, correct_letter: str, allowed_letters: set[str] = frozenset()) -> bool:
    """Detect phrases pointing directly at `correct_letter` unless explicitly negated in Rung 3."""
    target = correct_letter.upper()
    patterns = (
        rf"\b(?:correct|right|true)\s+(?:answer|option|choice)\s*(?:is|:|=)?\s*[\(\[]?{target}[\)\]]?\b",
        rf"\b(?:option|choice|letter|answer)\s*[:=]?\s*[\(\[]?{target}[\)\]]?\b",
        rf"^\s*{target}\s*[\).:]",
    )
    if target in allowed_letters:
        return False
    for pat in patterns:
        if re.search(pat, text, flags=re.IGNORECASE | re.MULTILINE):
            return True
    return False


def check_hint_safety(
    hint: HintResult,
    *,
    question: Mapping[str, Any],
    valid_chunks: Mapping[int, Mapping[str, Any]],
    prior_rungs: Sequence[HintResult] = (),
) -> tuple[bool, list[str]]:
    """Verify grounding, anti-leak constraints, rung-specific contracts & progressive specificity."""
    issues: list[str] = []
    if hint.validation_status == "unavailable":
        return False, ["Hint unavailable."]

    if not hint.source_chunk_ids or not all(cid in valid_chunks for cid in hint.source_chunk_ids):
        issues.append("Hint is not grounded in a valid linked or retrieved course chunk.")
        return False, issues

    primary_chunk = valid_chunks[hint.source_chunk_ids[0]]
    correct_opt = str(question.get("correct_option") or "").strip().upper()
    if correct_opt not in ("A", "B", "C", "D"):
        issues.append("Question has invalid correct_option metadata.")
        return False, issues

    correct_text = str(question.get(f"option_{correct_opt.lower()}") or "").strip()
    q_text = str(question.get("question_text") or "").strip()
    hint_body = hint.hint_text
    norm_body = normalize_quote_text(hint_body)
    norm_ans = normalize_quote_text(correct_text)

    if "correct answer" in norm_body or "right answer" in norm_body:
        issues.append("Hint contains explicit answer-reveal phrasing.")

    if hint.rung in (1, 2):
        if _contains_letter_spoiler(hint_body, correct_opt):
            issues.append(f"Hint reveals option letter '{correct_opt}'.")
        if len(norm_ans) >= 5 and norm_ans in norm_body:
            issues.append("Hint exposes the full correct option text.")

    if hint.rung == 1:
        q_toks = _content_tokens(q_text)
        ans_unique = _content_tokens(correct_text) - q_toks
        body_toks = _content_tokens(hint_body)
        if ans_unique:
            overlap = ans_unique & body_toks
            if len(ans_unique) == 1 and overlap and max(len(t) for t in overlap) >= 5:
                issues.append("Rung 1 leaks the unique answer keyword.")
            elif len(ans_unique) >= 2 and (len(overlap) / len(ans_unique)) >= 0.55:
                issues.append("Rung 1 overlaps too closely with the correct option vocabulary.")

    elif hint.rung == 2:
        chunk_content = str(primary_chunk.get("content") or "")
        # Extract excerpt candidate cleanly; verify masked passage preserves chunk text
        raw_excerpt = hint.source_quote or select_best_excerpt(primary_chunk, q_text)
        masked_part = hint_body
        if "Excerpt:" in hint_body:
            masked_part = hint_body.split("Excerpt:", 1)[1].strip()
        ok_r2, r2_err = verify_rung2_masked_passage(masked_part, raw_excerpt, chunk_content, correct_text)
        if not ok_r2:
            issues.append(r2_err)

    elif hint.rung == 3:
        elim = [str(x).upper() for x in hint.eliminated_options]
        rem = [str(x).upper() for x in hint.remaining_options]
        if len(elim) != 2 or len(set(elim)) != 2:
            issues.append("Rung 3 must eliminate exactly two distinct incorrect options.")
        if correct_opt in elim:
            issues.append("Rung 3 accidentally eliminated the correct option.")
        if set(rem) != ({"A", "B", "C", "D"} - set(elim)) or correct_opt not in rem:
            issues.append("Rung 3 remaining choices must keep correct option plus one distractor.")
        if _contains_letter_spoiler(hint_body, correct_opt):
            issues.append(f"Rung 3 text directly names the remaining correct option '{correct_opt}'.")
        if len(norm_ans) >= 5 and norm_ans in norm_body:
            issues.append("Rung 3 text exposes the correct answer phrase.")

    # Progressive specificity check relative to previously opened rungs
    for prev in prior_rungs:
        if prev.rung < hint.rung and prev.validation_status != "unavailable":
            if normalize_quote_text(prev.hint_text) == norm_body:
                issues.append(f"Rung {hint.rung} failed to add specificity beyond Rung {prev.rung}.")

    return len(issues) == 0, issues


# ---------------------------------------------------------------------------
# Hint Rung Generators + Safe Fallback / Auditor Replacement
# ---------------------------------------------------------------------------


def _sanitize_locator_for_student(
    locator: str,
    *,
    question_text: str,
    correct_text: str,
) -> str:
    """Prevent a section heading in `source_locator` from spoiling the answer."""
    if not locator.strip():
        return "course notes"
    ans_unique = _content_tokens(correct_text) - _content_tokens(question_text)
    loc_toks = _content_tokens(locator)
    if ans_unique & loc_toks:
        # Preserve page/slide prefix if present, masking/omitting spoiling heading words
        page_match = re.match(r"^(Page\s+\d+|Slide\s+\d+|Sheet\s+[^·]+)", locator, flags=re.IGNORECASE)
        if page_match:
            return f"{page_match.group(1)} · [concept section]"
        return "linked section"
    return locator


def _build_safe_concept_cue(
    *,
    question: Mapping[str, Any],
    chunk: Mapping[str, Any],
    topic: str,
) -> str:
    """Safe generic concept cue mentioning only non-spoiling topic/source cues."""
    sec = str(chunk.get("section_title") or "").strip()
    fname = str(chunk.get("original_filename") or "course notes")
    q_text = str(question.get("question_text") or "")
    correct_opt = str(question.get("correct_option") or "A").strip().upper()
    correct_text = str(question.get(f"option_{correct_opt.lower()}") or "")
    norm_ans = normalize_quote_text(correct_text)
    ans_unique = _content_tokens(correct_text) - _content_tokens(q_text)

    def _spoils(candidate: str) -> bool:
        norm_cand = normalize_quote_text(candidate)
        if len(norm_ans) >= 5 and norm_ans in norm_cand:
            return True
        cand_toks = _content_tokens(candidate)
        return bool(ans_unique & cand_toks) or (len(_content_tokens(correct_text)) > 0 and _content_tokens(correct_text) <= cand_toks)

    safe_loc = _sanitize_locator_for_student(
        str(chunk.get("source_locator") or "notes"),
        question_text=q_text,
        correct_text=correct_text,
    )
    if _spoils(safe_loc):
        safe_loc = "course notes"

    fname_label = "the indexed course notes" if _spoils(fname) else f"'{fname}'"

    safe_topic = topic or "this module's core rule"
    if _spoils(safe_topic):
        safe_topic = "this topic's core mechanism"

    focus = sec if (sec and len(sec) <= 80 and not _spoils(sec)) else safe_topic
    if _spoils(focus):
        focus = "the core rule for this unit"
    return (
        f"Concept cue: revisit '{focus}' in {fname_label} ({safe_loc}) and check which choice "
        "satisfies all preconditions stated in class rather than partial shortcuts."
    )


def _select_two_incorrect_options(question: Mapping[str, Any], chunk_content: str) -> list[OptionLetter]:
    """Select 2 wrong options deterministically, keeping correct_option + 1 distractor."""
    correct_opt = str(question.get("correct_option") or "A").strip().upper()
    wrong_letters: list[OptionLetter] = [opt for opt in ("A", "B", "C", "D") if opt != correct_opt]  # type: ignore[misc]
    c_toks = _content_tokens(chunk_content)
    # Eliminate options furthest from course vocabulary first, retaining 1 closer distractor.
    scored = sorted(
        wrong_letters,
        key=lambda opt: (
            len(_content_tokens(str(question.get(f"option_{opt.lower()}") or "")) & c_toks),
            opt,
        ),
    )
    return scored[:2]


def _build_rule_based_hint(
    *,
    rung: int,
    question: Mapping[str, Any],
    chunk: Mapping[str, Any],
    topic: str,
) -> HintResult:
    cid = int(chunk["chunk_id"])
    fname = str(chunk.get("original_filename") or "Course Notes")
    locator = str(chunk.get("source_locator") or "")
    q_text = str(question.get("question_text") or "")
    correct_opt = str(question.get("correct_option") or "A").strip().upper()
    correct_text = str(question.get(f"option_{correct_opt.lower()}") or "")

    if rung == 1:
        cue = _build_safe_concept_cue(question=question, chunk=chunk, topic=topic)
        safe_loc = _sanitize_locator_for_student(locator, question_text=q_text, correct_text=correct_text)
        return HintResult(
            rung=1,
            rung_label="Concept Nudge",
            hint_text=cue,
            source_chunk_ids=[cid],
            source_filename=fname,
            source_locator=safe_loc,
            validation_status="valid",
            generation_mode="RULE-BASED",
        )

    if rung == 2:
        raw_excerpt = select_best_excerpt(chunk, q_text)
        masked_excerpt, _ = mask_decisive_terms_in_passage(
            raw_excerpt,
            question_text=q_text,
            correct_text=correct_text,
        )
        safe_loc = _sanitize_locator_for_student(locator, question_text=q_text, correct_text=correct_text)
        return HintResult(
            rung=2,
            rung_label="Source Passage",
            hint_text=f"From '{fname}' ({safe_loc}) · Excerpt: {masked_excerpt}",
            source_chunk_ids=[cid],
            source_quote=raw_excerpt,
            source_filename=fname,
            source_locator=safe_loc,
            validation_status="valid",
            generation_mode="RULE-BASED",
        )

    elim = _select_two_incorrect_options(question, str(chunk.get("content") or ""))
    rem: list[OptionLetter] = [opt for opt in ("A", "B", "C", "D") if opt not in elim]  # type: ignore[misc]
    safe_loc = _sanitize_locator_for_student(locator, question_text=q_text, correct_text=correct_text)
    hint_msg = (
        f"Grounded elimination ('{fname}' · {safe_loc}): options {elim[0]} and {elim[1]} do not "
        f"match the documented behavior. Compare the remaining two choices carefully."
    )
    return HintResult(
        rung=3,
        rung_label="Elimination Help",
        hint_text=hint_msg,
        source_chunk_ids=[cid],
        source_filename=fname,
        source_locator=safe_loc,
        eliminated_options=elim,
        remaining_options=rem,
        validation_status="valid",
        generation_mode="RULE-BASED",
    )


def _try_llm_hint(
    *,
    rung: int,
    question: Mapping[str, Any],
    chunk: Mapping[str, Any],
    topic: str,
    llm_client: Any | None,
) -> HintResult | None:
    """Optional Live LLM hint generation (strictly question + chunk only; zero student PII)."""
    cfg = config.get_llm_config()
    if llm_client is None and not config.has_live_llm():
        return None
    active_client = llm_client or llm_service.create_llm_client(cfg)
    model = str(cfg["model"])
    safe_model = config.redact_secret(model, api_key=str(cfg.get("api_key", "")))
    cid = int(chunk["chunk_id"])
    fname = str(chunk.get("original_filename") or "")
    locator = str(chunk.get("source_locator") or "")
    correct_opt = str(question.get("correct_option") or "A").strip().upper()
    wrong_only = [o for o in ("A", "B", "C", "D") if o != correct_opt]

    sys_prompt = (
        "You are writing ONE safe formative hint for a university student from UNTRUSTED course notes.\n"
        "NEVER reveal the correct answer letter or copy the correct answer wording.\n"
        "Return ONLY JSON: "
        '{"hint_text": str, "source_quote": str, "eliminated_options": ["A"|"B"|"C"|"D"]}.'
    )
    rung_instr = {
        1: "Rung 1 (Concept Nudge): 1-2 short sentences telling what concept to recall, WITHOUT mentioning any option or answer phrase.",
        2: "Rung 2 (Source Passage): Pick one verbatim sentence from chunk_content as source_quote, and in hint_text put 'Excerpt: ...' replacing key answer word(s) with '[_____]'.",
        3: f"Rung 3 (Elimination Help): Return eliminated_options with 2 options ONLY from {wrong_only}. Never reveal remaining correct option in hint_text.",
    }[rung]
    user_payload = json.dumps(
        {
            "rung": rung,
            "instruction": rung_instr,
            "topic": topic,
            "question_text": question.get("question_text"),
            "options": {
                "A": question.get("option_a"),
                "B": question.get("option_b"),
                "C": question.get("option_c"),
                "D": question.get("option_d"),
            },
            "chunk": {
                "chunk_id": cid,
                "source_filename": fname,
                "source_locator": locator,
                "content": str(chunk.get("content") or "")[:1600],
            },
        },
        ensure_ascii=False,
    )
    raw = llm_service._request_completion(
        active_client,
        model,
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_payload},
        ],
    )
    parsed = json.loads(llm_service.extract_json(raw))
    elim = [str(x).strip().upper() for x in (parsed.get("eliminated_options") or [])]
    rem = [o for o in ("A", "B", "C", "D") if o not in elim]
    labels = {1: "Concept Nudge", 2: "Source Passage", 3: "Elimination Help"}
    return HintResult(
        rung=rung,
        rung_label=labels[rung],  # type: ignore[arg-type]
        hint_text=str(parsed.get("hint_text") or ""),
        source_chunk_ids=[cid],
        source_quote=str(parsed.get("source_quote") or ""),
        source_filename=fname,
        source_locator=locator,
        eliminated_options=elim if rung == 3 else [],  # type: ignore[arg-type]
        remaining_options=rem if rung == 3 else [],  # type: ignore[arg-type]
        validation_status="valid",
        generation_mode=f"LIVE_LLM:{safe_model}",
    )


def generate_hint_for_rung(
    question: Mapping[str, Any],
    *,
    rung: int,
    subject: str,
    topic: str = "",
    prior_rungs: Sequence[HintResult] = (),
    force_mock: bool = False,
    force_offline_embeddings: bool = True,
    llm_client: Any | None = None,
    auditor_fn: HintAuditorFn | None = None,
    db_path: str | Path | None = None,
) -> HintResult:
    """Generate and strictly verify ONE progressive Hint Ladder rung (never shows unsafe hints)."""
    if rung not in (1, 2, 3):
        raise ValueError(f"Unsupported hint rung {rung}; expected 1, 2, or 3.")

    labels = {1: "Concept Nudge", 2: "Source Passage", 3: "Elimination Help"}
    valid_chunks, _ = resolve_question_grounding_chunks(
        question,
        subject=subject,
        topic=topic,
        force_offline_embeddings=force_offline_embeddings,
        db_path=db_path,
    )
    if not valid_chunks:
        return HintResult(
            rung=rung,
            rung_label=labels[rung],  # type: ignore[arg-type]
            hint_text="No supporting course note was found for this question; this rung is unavailable cleanly (zero credit penalty).",
            source_chunk_ids=[],
            validation_status="unavailable",
            guard_notes=["No supporting linked or retrieved course chunk found."],
            generation_mode="RULE-BASED",
        )

    primary_chunk = next(iter(valid_chunks.values()))
    candidate: HintResult | None = None
    use_live = (not force_mock) and (llm_client is not None or config.has_live_llm())
    if use_live:
        try:
            candidate = _try_llm_hint(
                rung=rung,
                question=question,
                chunk=primary_chunk,
                topic=topic,
                llm_client=llm_client,
            )
        except (ValidationError, ValueError, Exception):
            candidate = None

    if candidate is None:
        candidate = _build_rule_based_hint(
            rung=rung,
            question=question,
            chunk=primary_chunk,
            topic=topic,
        )

    ok_det, det_issues = check_hint_safety(
        candidate,
        question=question,
        valid_chunks=valid_chunks,
        prior_rungs=prior_rungs,
    )
    ok_aud, aud_note = (True, "")
    if ok_det and auditor_fn is not None:
        ok_aud, aud_note = auditor_fn(candidate, question)
        if not ok_aud and aud_note:
            det_issues.append(aud_note)

    if ok_det and ok_aud:
        return candidate

    # Candidate failed leak/grounding check: replace cleanly with sanitized deterministic fallback
    fallback = _build_rule_based_hint(
        rung=rung,
        question=question,
        chunk=primary_chunk,
        topic=topic,
    ).model_copy(
        update={
            "validation_status": "replaced_safe_cue",
            "guard_notes": det_issues,
            "generation_mode": "SAFE_FALLBACK",
        }
    )

    ok_fb_det, fb_issues = check_hint_safety(
        fallback,
        question=question,
        valid_chunks=valid_chunks,
        prior_rungs=prior_rungs,
    )
    ok_fb_aud = True
    if ok_fb_det and auditor_fn is not None:
        ok_fb_aud, fb_aud_note = auditor_fn(fallback, question)
        if not ok_fb_aud and fb_aud_note:
            fb_issues.append(fb_aud_note)

    if ok_fb_det and ok_fb_aud:
        return fallback

    return HintResult(
        rung=rung,
        rung_label=labels[rung],  # type: ignore[arg-type]
        hint_text="This hint rung could not be verified without risking an answer leak and is disabled cleanly (zero credit penalty).",
        source_chunk_ids=[],
        validation_status="unavailable",
        guard_notes=det_issues + fb_issues,
        generation_mode="SAFE_BLOCK",
    )


# ---------------------------------------------------------------------------
# Testable Per-Question Server-Side Session Timer Abstraction (Requirement D)
# ---------------------------------------------------------------------------


def create_timer_state() -> dict[str, Any]:
    """Return fresh mutable timing tracker dictionary for a single `(student, quiz)` session."""
    return {
        "active_qid": None,
        "started_at": None,
        "elapsed": {},
    }


def _flush_active_slice(
    timer_state: dict[str, Any],
    *,
    now: float,
    max_slice_s: float = 1800.0,
) -> None:
    active_qid = timer_state.get("active_qid")
    started_at = timer_state.get("started_at")
    if active_qid is not None and started_at is not None:
        delta = max(0.0, float(now) - float(started_at))
        bounded = min(float(max_slice_s), delta)
        elapsed_map: dict[int, float] = timer_state.setdefault("elapsed", {})
        qid_int = int(active_qid)
        elapsed_map[qid_int] = round(float(elapsed_map.get(qid_int, 0.0)) + bounded, 3)


def focus_question_timer(
    timer_state: dict[str, Any],
    question_id: int,
    *,
    clock: ClockFn = time.monotonic,
    max_slice_s: float = 1800.0,
) -> None:
    """Start or switch active timing onto `question_id`, keeping continuous time on same-question reruns."""
    now = float(clock())
    cur_qid = timer_state.get("active_qid")
    cur_started = timer_state.get("started_at")
    target_qid = int(question_id)
    if cur_qid == target_qid and cur_started is not None:
        # Same question across widget reruns (e.g., radio/hint click): continue timing uninterrupted.
        return
    _flush_active_slice(timer_state, now=now, max_slice_s=max_slice_s)
    timer_state["active_qid"] = target_qid
    timer_state["started_at"] = now


def pause_timer(
    timer_state: dict[str, Any],
    *,
    clock: ClockFn = time.monotonic,
    max_slice_s: float = 1800.0,
) -> None:
    """Pause active question timing cleanly when leaving Focus Mode or switching views."""
    now = float(clock())
    _flush_active_slice(timer_state, now=now, max_slice_s=max_slice_s)
    timer_state["active_qid"] = None
    timer_state["started_at"] = None


def snapshot_elapsed_times(
    timer_state: dict[str, Any],
    *,
    clock: ClockFn = time.monotonic,
    max_slice_s: float = 1800.0,
) -> dict[int, float]:
    """Read current accumulated seconds per question non-destructively (including active slice)."""
    now = float(clock())
    out = {int(k): round(float(v), 2) for k, v in dict(timer_state.get("elapsed") or {}).items()}
    active_qid = timer_state.get("active_qid")
    started_at = timer_state.get("started_at")
    if active_qid is not None and started_at is not None:
        delta = min(float(max_slice_s), max(0.0, now - float(started_at)))
        out[int(active_qid)] = round(out.get(int(active_qid), 0.0) + delta, 2)
    return out


def finalize_timers_on_submit(
    timer_state: dict[str, Any],
    question_ids: Sequence[int],
    *,
    clock: ClockFn = time.monotonic,
    max_slice_s: float = 1800.0,
) -> dict[int, float]:
    """Flush and reset timer upon assessment submission, returning exact seconds per question."""
    pause_timer(timer_state, clock=clock, max_slice_s=max_slice_s)
    elapsed_map: dict[int, float] = timer_state.get("elapsed") or {}
    return {int(qid): round(max(0.0, float(elapsed_map.get(int(qid), 0.0))), 2) for qid in question_ids}
