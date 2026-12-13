"""SQLite persistence layer (`quiz_app.db`) for QuizForge AI.

Manages the five normalized tables (`quizzes`, `questions`, `attempts`,
`attempt_answers`, `generation_logs`) with `PRAGMA foreign_keys = ON` on every
connection, single-transaction writes, whitelisted previews, and UTC-to-local
timestamp conversion for display.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import statistics
from typing import Any

import config
from schemas import QuestionMisconceptionsPayload, QuizPayload
import scoring

ALLOWED_TABLES: tuple[str, ...] = (
    "quizzes",
    "questions",
    "attempts",
    "attempt_answers",
    "generation_logs",
)
_ALLOWED_TABLE_SET = frozenset(ALLOWED_TABLES)

COURSE_BRAIN_TABLES: tuple[str, ...] = (
    "source_documents",
    "source_chunks",
    "chunk_embeddings",
    "quiz_workflow",
    "question_intelligence",
    "question_evidence",
    "question_audits",
    "question_receipt_events",
    "quiz_settings",
    "attempt_question_diagnostics",
    "question_misconceptions",
    "attempt_origin",
    "student_concept_mastery",
    "student_review_schedule",
    "adaptive_sessions",
    "adaptive_session_items",
    "question_item_stats",
    "question_repair_proposals",
    "galaxy_coverage_events",
)
_ALL_ALLOWED_TABLE_SET = frozenset(ALLOWED_TABLES + COURSE_BRAIN_TABLES)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quizzes (
    quiz_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS questions (
    question_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    question_text TEXT NOT NULL,
    option_a TEXT NOT NULL,
    option_b TEXT NOT NULL,
    option_c TEXT NOT NULL,
    option_d TEXT NOT NULL,
    correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D')),
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    student_name TEXT NOT NULL,
    score INTEGER NOT NULL,
    total_questions INTEGER NOT NULL,
    unanswered INTEGER NOT NULL DEFAULT 0,
    percentage REAL NOT NULL,
    attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D')),
    is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1)),
    PRIMARY KEY(attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS generation_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK(mode IN ('LIVE_LLM','MOCK_MODE','SEED')),
    model_used TEXT,
    validation_status TEXT,
    latency_ms INTEGER,
    raw_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_questions_quiz_id ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id ON attempts(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempt_answers_attempt_id ON attempt_answers(attempt_id);
"""

_COURSE_BRAIN_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS source_documents (
    document_id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_filename TEXT NOT NULL,
    content_sha256 TEXT NOT NULL UNIQUE,
    subject TEXT NOT NULL DEFAULT 'General',
    file_type TEXT NOT NULL CHECK(file_type IN ('pdf','docx','pptx','txt','md','csv','json','xlsx')),
    file_size INTEGER NOT NULL CHECK(file_size >= 0),
    page_or_sheet_count INTEGER NOT NULL DEFAULT 0 CHECK(page_or_sheet_count >= 0),
    ingestion_status TEXT NOT NULL CHECK(ingestion_status IN ('pending','indexed','partial','failed','archived')),
    extraction_error TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS source_chunks (
    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES source_documents(document_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL CHECK(chunk_index >= 0),
    page_number INTEGER NULL CHECK(page_number IS NULL OR page_number >= 1),
    section_title TEXT NULL,
    source_locator TEXT NOT NULL,
    content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(document_id, chunk_index)
);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_id INTEGER PRIMARY KEY REFERENCES source_chunks(chunk_id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL CHECK(dimensions > 0),
    vector_blob BLOB NOT NULL,
    vector_kind TEXT NOT NULL CHECK(vector_kind IN ('dense_neural','hashed_tfidf')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quiz_workflow (
    quiz_id INTEGER PRIMARY KEY REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('draft','published','bank','archived')),
    quiz_code TEXT UNIQUE NULL,
    source_type TEXT NOT NULL CHECK(source_type IN ('ai_generated','ai_grounded','manual','seed','bank_import','adaptive')),
    published_at TIMESTAMP NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS question_intelligence (
    question_id INTEGER PRIMARY KEY REFERENCES questions(question_id) ON DELETE CASCADE,
    concept TEXT NOT NULL,
    bloom_level TEXT NOT NULL DEFAULT 'Understand' CHECK(bloom_level IN ('Remember','Understand','Apply','Analyze','Evaluate','Create')),
    tags_json TEXT NOT NULL DEFAULT '[]',
    provenance TEXT NOT NULL CHECK(provenance IN ('faculty','bank_import','ai_draft','ai_verified')),
    quality_score REAL NULL CHECK(quality_score IS NULL OR (quality_score >= 0.0 AND quality_score <= 100.0)),
    review_status TEXT NOT NULL CHECK(review_status IN ('draft','needs_review','approved','rejected')),
    prompt_version TEXT NOT NULL DEFAULT 'v1',
    generator_model TEXT NULL,
    source_reference TEXT NULL,
    duplicate_flag TEXT NULL,
    repair_count INTEGER NOT NULL DEFAULT 0 CHECK(repair_count >= 0),
    style_example_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_status TEXT NOT NULL DEFAULT 'evidence_missing' CHECK(evidence_status IN ('evidence_missing','evidence_failed','evidence_verified','faculty_approved')),
    audit_verdict TEXT NULL CHECK(audit_verdict IS NULL OR audit_verdict IN ('pass','revise','reject')),
    audit_mode TEXT NULL CHECK(audit_mode IS NULL OR audit_mode IN ('AI_AUDITED','RULE-BASED')),
    question_style TEXT NOT NULL DEFAULT 'Conceptual',
    supersedes_question_id INTEGER NULL REFERENCES questions(question_id) ON DELETE SET NULL,
    is_retired INTEGER NOT NULL DEFAULT 0 CHECK(is_retired IN (0,1)),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS question_evidence (
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    chunk_id INTEGER NOT NULL REFERENCES source_chunks(chunk_id) ON DELETE RESTRICT,
    evidence_quote TEXT NOT NULL,
    verification_method TEXT NOT NULL CHECK(verification_method IN ('exact_substring','fuzzy_token','fts_overlap','llm_verified','faculty_linked')),
    support_explanation TEXT NOT NULL DEFAULT '',
    provider_citations_json TEXT NOT NULL DEFAULT '[]',
    source_locator TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (question_id, chunk_id)
);

CREATE TABLE IF NOT EXISTS question_audits (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    audit_mode TEXT NOT NULL CHECK(audit_mode IN ('AI_AUDITED','RULE-BASED')),
    auditor_model TEXT NOT NULL,
    quality_score REAL NOT NULL CHECK(quality_score >= 0.0 AND quality_score <= 100.0),
    verdict TEXT NOT NULL CHECK(verdict IN ('pass','revise','reject')),
    dimensions_json TEXT NOT NULL,
    deterministic_blockers_json TEXT NOT NULL DEFAULT '[]',
    findings_json TEXT NOT NULL DEFAULT '[]',
    suggested_repair TEXT NOT NULL DEFAULT '',
    pass_threshold REAL NOT NULL DEFAULT 75.0,
    revise_threshold REAL NOT NULL DEFAULT 50.0,
    repair_round INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS question_receipt_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK(event_type IN (
        'generated',
        'evidence_checked',
        'audited',
        'rewritten',
        'faculty_edited',
        'approved',
        'rejected',
        'published',
        'cloned_version'
    )),
    actor TEXT NOT NULL DEFAULT 'system',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quiz_settings (
    quiz_id INTEGER PRIMARY KEY REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    hints_enabled INTEGER NOT NULL DEFAULT 1 CHECK(hints_enabled IN (0,1)),
    credit_preset TEXT NOT NULL DEFAULT 'standard' CHECK(credit_preset IN ('standard','gentle','strict')),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS attempt_question_diagnostics (
    diagnostic_id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    confidence TEXT NULL CHECK(confidence IN ('guess','sure','certain')),
    time_seconds REAL NOT NULL DEFAULT 0.0 CHECK(time_seconds >= 0.0),
    hint_level INTEGER NOT NULL DEFAULT 0 CHECK(hint_level BETWEEN 0 AND 3),
    awarded_credit REAL NOT NULL CHECK(awarded_credit >= 0.0 AND awarded_credit <= 1.0),
    credit_preset TEXT NOT NULL DEFAULT 'standard',
    evidence_chunk_id INTEGER NULL REFERENCES source_chunks(chunk_id) ON DELETE SET NULL,
    evidence_quote TEXT NOT NULL DEFAULT '',
    evidence_locator TEXT NOT NULL DEFAULT '',
    error_class TEXT NULL,
    misconception_id INTEGER NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS question_misconceptions (
    misconception_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    option_key TEXT NOT NULL CHECK(option_key IN ('A','B','C','D')),
    misconception_label TEXT NOT NULL DEFAULT 'unclassified',
    description TEXT NOT NULL DEFAULT '',
    corrective_explanation TEXT NOT NULL DEFAULT '',
    supporting_chunk_id INTEGER NULL REFERENCES source_chunks(chunk_id) ON DELETE SET NULL,
    evidence_quote TEXT NOT NULL DEFAULT '',
    verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),
    source TEXT NOT NULL DEFAULT 'unclassified'
        CHECK(source IN ('ai_verified','faculty','bank_import','rule_based','unclassified')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(question_id, option_key)
);

CREATE TABLE IF NOT EXISTS attempt_origin (
    attempt_id INTEGER PRIMARY KEY REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    origin TEXT NOT NULL DEFAULT 'live_demo' CHECK(origin IN ('live_demo','seeded_demo')),
    seed_profile TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS student_concept_mastery (
    student_name TEXT NOT NULL,
    subject TEXT NOT NULL,
    concept TEXT NOT NULL,
    ability_estimate REAL NOT NULL DEFAULT 0.50 CHECK(ability_estimate >= 0.05 AND ability_estimate <= 0.95),
    mastery_band TEXT NOT NULL DEFAULT 'Building Baseline'
        CHECK(mastery_band IN ('Building Baseline','Needs Practice','Developing','Proficient','Strong')),
    raw_correct_count INTEGER NOT NULL DEFAULT 0 CHECK(raw_correct_count >= 0),
    raw_attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(raw_attempt_count >= 0),
    hint_adjusted_credit_sum REAL NOT NULL DEFAULT 0.0 CHECK(hint_adjusted_credit_sum >= 0.0),
    last_delta REAL NOT NULL DEFAULT 0.0,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (student_name, subject, concept)
);

CREATE TABLE IF NOT EXISTS student_review_schedule (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_name TEXT NOT NULL,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    concept TEXT NOT NULL,
    next_due_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    interval_days REAL NOT NULL DEFAULT 1.0 CHECK(interval_days >= 0.5),
    repetition_count INTEGER NOT NULL DEFAULT 0 CHECK(repetition_count >= 0),
    last_reviewed_at TIMESTAMP NULL,
    status TEXT NOT NULL DEFAULT 'due' CHECK(status IN ('pending','due','completed','snoozed')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(student_name, question_id)
);

CREATE TABLE IF NOT EXISTS adaptive_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_name TEXT NOT NULL,
    subject TEXT NOT NULL,
    concepts_json TEXT NOT NULL DEFAULT '[]',
    target_length INTEGER NOT NULL CHECK(target_length >= 1),
    hints_enabled INTEGER NOT NULL DEFAULT 1 CHECK(hints_enabled IN (0,1)),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','ended_early')),
    answered_count INTEGER NOT NULL DEFAULT 0 CHECK(answered_count >= 0),
    raw_correct_count INTEGER NOT NULL DEFAULT 0 CHECK(raw_correct_count >= 0),
    hint_adjusted_sum REAL NOT NULL DEFAULT 0.0 CHECK(hint_adjusted_sum >= 0.0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP NULL
);

CREATE TABLE IF NOT EXISTS adaptive_session_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES adaptive_sessions(session_id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL CHECK(step_number >= 1),
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    concept TEXT NOT NULL,
    selection_reason TEXT NOT NULL,
    selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D')),
    is_correct INTEGER NULL CHECK(is_correct IN (0,1)),
    confidence TEXT NULL CHECK(confidence IN ('guess','sure','certain')),
    hint_level INTEGER NOT NULL DEFAULT 0 CHECK(hint_level BETWEEN 0 AND 3),
    awarded_credit REAL NOT NULL DEFAULT 0.0 CHECK(awarded_credit >= 0.0 AND awarded_credit <= 1.0),
    time_seconds REAL NOT NULL DEFAULT 0.0 CHECK(time_seconds >= 0.0),
    theta_before REAL NOT NULL,
    theta_after REAL NOT NULL,
    answered_at TIMESTAMP NULL,
    UNIQUE(session_id, question_id)
);

CREATE TABLE IF NOT EXISTS question_item_stats (
    question_id INTEGER PRIMARY KEY REFERENCES questions(question_id) ON DELETE CASCADE,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
    correct_count INTEGER NOT NULL DEFAULT 0 CHECK(correct_count >= 0),
    empirical_difficulty REAL NULL,
    distractor_counts_json TEXT NOT NULL DEFAULT '{"A":0,"B":0,"C":0,"D":0,"NULL":0}',
    dead_distractors_json TEXT NOT NULL DEFAULT '[]',
    discrimination_estimate REAL NULL,
    suspected_miskey INTEGER NOT NULL DEFAULT 0 CHECK(suspected_miskey IN (0,1)),
    difficulty_mismatch INTEGER NOT NULL DEFAULT 0 CHECK(difficulty_mismatch IN (0,1)),
    health_flags_json TEXT NOT NULL DEFAULT '[]',
    faculty_resolution TEXT NOT NULL DEFAULT 'open'
        CHECK(faculty_resolution IN ('open','snoozed','false_positive','revision_pending','resolved')),
    resolution_note TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS question_repair_proposals (
    proposal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    candidate_question_id INTEGER NULL REFERENCES questions(question_id) ON DELETE SET NULL,
    proposed_question_text TEXT NOT NULL,
    proposed_option_a TEXT NOT NULL,
    proposed_option_b TEXT NOT NULL,
    proposed_option_c TEXT NOT NULL,
    proposed_option_d TEXT NOT NULL,
    proposed_correct_option TEXT NOT NULL CHECK(proposed_correct_option IN ('A','B','C','D')),
    proposed_explanation TEXT NOT NULL,
    evidence_chunk_id INTEGER NULL REFERENCES source_chunks(chunk_id) ON DELETE SET NULL,
    evidence_quote TEXT NOT NULL DEFAULT '',
    audit_score REAL NULL,
    audit_verdict TEXT NULL,
    findings_json TEXT NOT NULL DEFAULT '[]',
    trigger_flags_json TEXT NOT NULL DEFAULT '[]',
    repair_mode TEXT NOT NULL DEFAULT 'RULE-BASED',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','approved','rejected','snoozed','false_positive')),
    reviewer_note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMP NULL
);

CREATE TABLE IF NOT EXISTS galaxy_coverage_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    concept TEXT NOT NULL,
    source_document_id INTEGER NULL REFERENCES source_documents(document_id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'faculty',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_source_docs_status ON source_documents(ingestion_status);
CREATE INDEX IF NOT EXISTS idx_source_docs_subject ON source_documents(subject);
CREATE INDEX IF NOT EXISTS idx_source_chunks_doc_id ON source_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunk_emb_space ON chunk_embeddings(provider, model, dimensions, vector_kind);
CREATE INDEX IF NOT EXISTS idx_quiz_workflow_status ON quiz_workflow(status);
CREATE INDEX IF NOT EXISTS idx_qi_concept ON question_intelligence(concept);
CREATE INDEX IF NOT EXISTS idx_qi_review_status ON question_intelligence(review_status);
CREATE INDEX IF NOT EXISTS idx_qe_chunk_id ON question_evidence(chunk_id);
CREATE INDEX IF NOT EXISTS idx_qa_question_id ON question_audits(question_id);
CREATE INDEX IF NOT EXISTS idx_qre_question_id ON question_receipt_events(question_id);
CREATE INDEX IF NOT EXISTS idx_qre_quiz_id ON question_receipt_events(quiz_id);
CREATE INDEX IF NOT EXISTS idx_aqd_attempt_id ON attempt_question_diagnostics(attempt_id);
CREATE INDEX IF NOT EXISTS idx_aqd_question_id ON attempt_question_diagnostics(question_id);
CREATE INDEX IF NOT EXISTS idx_aqd_error_class ON attempt_question_diagnostics(error_class);
CREATE INDEX IF NOT EXISTS idx_qm_question_id ON question_misconceptions(question_id);
CREATE INDEX IF NOT EXISTS idx_qm_label ON question_misconceptions(misconception_label);
CREATE INDEX IF NOT EXISTS idx_ao_origin ON attempt_origin(origin);
CREATE INDEX IF NOT EXISTS idx_scm_student ON student_concept_mastery(student_name, subject);
CREATE INDEX IF NOT EXISTS idx_srs_student_due ON student_review_schedule(student_name, next_due_at, status);
CREATE INDEX IF NOT EXISTS idx_as_student ON adaptive_sessions(student_name, status);
CREATE INDEX IF NOT EXISTS idx_asi_session ON adaptive_session_items(session_id, step_number);
CREATE INDEX IF NOT EXISTS idx_qis_miskey ON question_item_stats(suspected_miskey);
CREATE INDEX IF NOT EXISTS idx_qrp_status ON question_repair_proposals(status, source_question_id);
CREATE INDEX IF NOT EXISTS idx_gce_subject ON galaxy_coverage_events(subject, concept);
"""

_FTS5_SCHEMA_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS source_chunks_fts USING fts5(
    content,
    section_title,
    source_locator,
    content='source_chunks',
    content_rowid='chunk_id',
    tokenize='porter unicode61'
);

CREATE TRIGGER IF NOT EXISTS source_chunks_ai AFTER INSERT ON source_chunks BEGIN
    INSERT INTO source_chunks_fts(rowid, content, section_title, source_locator)
    VALUES (new.chunk_id, new.content, COALESCE(new.section_title, ''), new.source_locator);
END;

CREATE TRIGGER IF NOT EXISTS source_chunks_ad AFTER DELETE ON source_chunks BEGIN
    INSERT INTO source_chunks_fts(source_chunks_fts, rowid, content, section_title, source_locator)
    VALUES ('delete', old.chunk_id, old.content, COALESCE(old.section_title, ''), old.source_locator);
END;

CREATE TRIGGER IF NOT EXISTS source_chunks_au AFTER UPDATE ON source_chunks BEGIN
    INSERT INTO source_chunks_fts(source_chunks_fts, rowid, content, section_title, source_locator)
    VALUES ('delete', old.chunk_id, old.content, COALESCE(old.section_title, ''), old.source_locator);
    INSERT INTO source_chunks_fts(rowid, content, section_title, source_locator)
    VALUES (new.chunk_id, new.content, COALESCE(new.section_title, ''), new.source_locator);
END;
"""


def _resolve_target_path(db_path: str | Path | None = None) -> Path:
    path = Path(db_path) if db_path is not None else config.get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def get_conn(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with FK enforcement, committing or rolling back cleanly."""
    target = _resolve_target_path(db_path)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> Path:
    """Create all five SQLite tables and indexes idempotently."""
    target = _resolve_target_path(db_path)
    with get_conn(target) as conn:
        conn.executescript(_SCHEMA_SQL)
    return target


def has_fts5(db_path: str | Path | None = None) -> bool:
    """Detect at runtime whether the active SQLite build supports FTS5."""
    try:
        with get_conn(db_path) as conn:
            opts = {str(r[0]) for r in conn.execute("PRAGMA compile_options").fetchall()}
            if "ENABLE_FTS5" in opts:
                return True
            conn.execute("CREATE VIRTUAL TABLE temp._fts5_probe USING fts5(x)")
            conn.execute("DROP TABLE temp._fts5_probe")
            return True
    except sqlite3.Error:
        return False


def _ensure_column(
    conn: sqlite3.Connection,
    table_name: str,
    column_name: str,
    column_ddl: str,
) -> None:
    """Idempotently add a column to an existing SQLite table when upgrading schemas."""
    cols = {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
    if column_name not in cols:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_ddl}")


def _migrate_receipts_schema(conn: sqlite3.Connection) -> None:
    """Upgrade existing Course Brain databases cleanly to support Feature 2 Receipts columns."""
    _ensure_column(conn, "question_intelligence", "repair_count", "repair_count INTEGER NOT NULL DEFAULT 0")
    _ensure_column(
        conn,
        "question_intelligence",
        "style_example_ids_json",
        "style_example_ids_json TEXT NOT NULL DEFAULT '[]'",
    )
    _ensure_column(
        conn,
        "question_intelligence",
        "evidence_status",
        "evidence_status TEXT NOT NULL DEFAULT 'evidence_missing'",
    )
    _ensure_column(conn, "question_intelligence", "audit_verdict", "audit_verdict TEXT NULL")
    _ensure_column(conn, "question_intelligence", "audit_mode", "audit_mode TEXT NULL")
    _ensure_column(
        conn,
        "question_intelligence",
        "question_style",
        "question_style TEXT NOT NULL DEFAULT 'Conceptual'",
    )
    _ensure_column(
        conn,
        "question_intelligence",
        "supersedes_question_id",
        "supersedes_question_id INTEGER NULL REFERENCES questions(question_id) ON DELETE SET NULL",
    )
    _ensure_column(
        conn,
        "question_evidence",
        "support_explanation",
        "support_explanation TEXT NOT NULL DEFAULT ''",
    )
    _ensure_column(
        conn,
        "question_evidence",
        "provider_citations_json",
        "provider_citations_json TEXT NOT NULL DEFAULT '[]'",
    )
    _ensure_column(
        conn,
        "question_evidence",
        "source_locator",
        "source_locator TEXT NOT NULL DEFAULT ''",
    )
    _ensure_column(conn, "question_intelligence", "is_retired", "is_retired INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "attempt_question_diagnostics", "error_class", "error_class TEXT NULL")
    _ensure_column(conn, "attempt_question_diagnostics", "misconception_id", "misconception_id INTEGER NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_qi_evidence_status ON question_intelligence(evidence_status)")


def _backfill_legacy_workflows(conn: sqlite3.Connection) -> None:
    """Idempotently register existing pre-migration quizzes and questions in supplementary metadata."""
    conn.execute(
        """
        INSERT OR IGNORE INTO quiz_workflow (quiz_id, status, quiz_code, source_type, published_at)
        SELECT
            q.quiz_id,
            'published',
            printf('QF-%05d', q.quiz_id),
            CASE
                WHEN COALESCE((
                    SELECT gl.mode FROM generation_logs gl
                    WHERE gl.quiz_id = q.quiz_id ORDER BY gl.log_id DESC LIMIT 1
                ), '') = 'SEED' THEN 'seed'
                WHEN COALESCE((
                    SELECT gl.model_used FROM generation_logs gl
                    WHERE gl.quiz_id = q.quiz_id ORDER BY gl.log_id DESC LIMIT 1
                ), '') IN ('manual-author', 'faculty-duplicate') THEN 'manual'
                ELSE 'ai_generated'
            END,
            q.created_at
        FROM quizzes AS q
        """
    )

    conn.execute(
        """
        INSERT OR IGNORE INTO question_intelligence (
            question_id, concept, bloom_level, tags_json, provenance, review_status, generator_model, evidence_status
        )
        SELECT
            qs.question_id,
            q.topic,
            'Understand',
            '[]',
            CASE
                WHEN COALESCE(qw.source_type, '') IN ('manual') THEN 'faculty'
                WHEN COALESCE(qw.source_type, '') = 'bank_import' THEN 'bank_import'
                WHEN COALESCE((
                    SELECT gl.mode FROM generation_logs gl
                    WHERE gl.quiz_id = q.quiz_id ORDER BY gl.log_id DESC LIMIT 1
                ), '') = 'LIVE_LLM' THEN 'ai_verified'
                ELSE 'ai_draft'
            END,
            CASE
                WHEN COALESCE(qw.status, 'published') = 'published' THEN 'approved'
                ELSE 'draft'
            END,
            (
                SELECT gl.model_used FROM generation_logs gl
                WHERE gl.quiz_id = q.quiz_id ORDER BY gl.log_id DESC LIMIT 1
            ),
            CASE
                WHEN COALESCE(qw.source_type, '') = 'manual' THEN 'faculty_approved'
                ELSE 'evidence_missing'
            END
        FROM questions AS qs
        INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
        LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
        """
    )
    conn.execute(
        """
        UPDATE question_intelligence
        SET evidence_status = 'faculty_approved'
        WHERE provenance = 'faculty' AND evidence_status = 'evidence_missing'
        """
    )
    if _table_exists(conn, "quiz_settings"):
        conn.execute(
            """
            INSERT OR IGNORE INTO quiz_settings (quiz_id, hints_enabled, credit_preset)
            SELECT quiz_id, 1, 'standard'
            FROM quizzes
            """
        )
    if _table_exists(conn, "attempt_origin"):
        conn.execute(
            """
            INSERT OR IGNORE INTO attempt_origin (attempt_id, origin, seed_profile)
            SELECT a.attempt_id, 'live_demo', ''
            FROM attempts AS a
            """
        )


def init_course_brain_db(db_path: str | Path | None = None) -> dict[str, Any]:
    """Ensure core 5 tables plus Feature 1 & 2 supplementary tables, FTS5, and migrations exist."""
    target = init_db(db_path)
    fts_ok = False
    with get_conn(target) as conn:
        first_setup = not _table_exists(conn, "source_documents")
        conn.executescript(_COURSE_BRAIN_SCHEMA_SQL)
        _migrate_receipts_schema(conn)
        if first_setup:
            try:
                conn.executescript(_FTS5_SCHEMA_SQL)
                fts_ok = True
            except sqlite3.Error:
                fts_ok = False
        else:
            fts_ok = _table_exists(conn, "source_chunks_fts")
        _backfill_legacy_workflows(conn)
    return {"db_path": target, "fts5_available": fts_ok}


def to_local(ts: str | None) -> str:
    """Convert a stored UTC SQLite timestamp string to local system time for display."""
    if not ts:
        return ""
    raw = str(ts).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt_utc = datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
            return dt_utc.astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    try:
        dt_iso = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt_iso.tzinfo is None:
            dt_iso = dt_iso.replace(tzinfo=timezone.utc)
        return dt_iso.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return raw


def format_quiz_code(quiz_id: int) -> str:
    """Derive a deterministic student join code cleanly from `quiz_id`."""
    return f"QF-{int(quiz_id):05d}"


def parse_quiz_code(raw_code: str) -> int | None:
    """Parse a deterministic quiz join code (`QF-00012` or `12`) to positive quiz_id."""
    cleaned = str(raw_code or "").strip()
    if not cleaned:
        return None
    match = re.fullmatch(r"(?:QF-)?0*(\d+)", cleaned, flags=re.IGNORECASE)
    if not match:
        return None
    val = int(match.group(1))
    return val if val >= 1 else None


def _extract_description_from_raw_json(raw_json: str | None) -> str:
    """Safely extract optional assessment description stored inside raw_json metadata."""
    if not raw_json:
        return ""
    try:
        parsed = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return ""
    if isinstance(parsed, dict):
        return str(parsed.get("description") or "").strip()
    return ""


def _inject_description_json(raw_json: str, description: str) -> str:
    """Attach optional quiz description inside raw_json without changing DB DDL."""
    desc = " ".join(description.strip().split())
    if not desc:
        return raw_json
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            parsed["description"] = desc[:300]
            return json.dumps(parsed, indent=2)
    except (json.JSONDecodeError, TypeError):
        pass
    return raw_json


def _extract_generation_meta(
    payload: QuizPayload,
    meta: Any | None,
) -> tuple[str, str, str, int, str]:
    """Normalize `GenerationResult` or dict metadata into generation_logs columns."""
    if meta is None:
        return (
            "MOCK_MODE",
            "mock-bank-v2",
            "VALIDATED",
            0,
            payload.model_dump_json(indent=2),
        )
    if isinstance(meta, Mapping):
        mode = str(meta.get("mode", "MOCK_MODE"))
        model_used = str(meta.get("model_used", ""))
        validation_status = str(meta.get("validation_status", "VALIDATED"))
        latency_ms = int(round(float(meta.get("latency_ms", 0) or 0)))
        raw_json = str(meta.get("raw_json") or payload.model_dump_json(indent=2))
        desc = str(meta.get("description") or "")
        if desc:
            raw_json = _inject_description_json(raw_json, desc)
        return (mode, model_used, validation_status, latency_ms, raw_json)

    mode = str(getattr(meta, "mode", "MOCK_MODE"))
    model_used = str(getattr(meta, "model_used", ""))
    validation_status = str(getattr(meta, "validation_status", "VALIDATED"))
    latency_ms = int(round(float(getattr(meta, "latency_ms", 0) or 0)))
    raw_json = str(getattr(meta, "raw_json", "") or payload.model_dump_json(indent=2))
    return (mode, model_used, validation_status, latency_ms, raw_json)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def save_quiz(
    payload: QuizPayload | Mapping[str, Any],
    meta: Any | None = None,
    db_path: str | Path | None = None,
    *,
    description: str = "",
    workflow_status: str = "published",
    source_type: str | None = None,
    intelligence_items: list[Mapping[str, Any]] | None = None,
    evidence_items: list[list[Mapping[str, Any]]] | None = None,
    hints_enabled: bool = True,
    credit_preset: str = "standard",
) -> int:
    """Persist a quiz, its questions, generation log, and optional workflow metadata atomically."""
    validated = payload if isinstance(payload, QuizPayload) else QuizPayload.model_validate(payload)
    if workflow_status not in ("draft", "published", "bank", "archived"):
        raise ValueError(f"Unsupported workflow_status: {workflow_status}")
    if credit_preset not in scoring.HINT_CREDIT_PRESETS:
        raise ValueError(f"Unsupported credit_preset: {credit_preset}")
    mode, model_used, validation_status, latency_ms, raw_json = _extract_generation_meta(
        validated, meta
    )
    if description.strip():
        raw_json = _inject_description_json(raw_json, description)
    if (not hints_enabled) or credit_preset != "standard":
        init_course_brain_db(db_path)
    else:
        init_db(db_path)

    with get_conn(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO quizzes (subject, topic, difficulty)
            VALUES (?, ?, ?)
            """,
            (validated.subject, validated.topic, validated.difficulty),
        )
        quiz_id = int(cursor.lastrowid)

        inserted_qids: list[int] = []
        for q in validated.questions:
            q_cur = conn.execute(
                """
                INSERT INTO questions (
                    quiz_id,
                    question_text,
                    option_a,
                    option_b,
                    option_c,
                    option_d,
                    correct_option,
                    explanation
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    q.question_text,
                    q.option_a,
                    q.option_b,
                    q.option_c,
                    q.option_d,
                    q.correct_option,
                    q.explanation,
                ),
            )
            inserted_qids.append(int(q_cur.lastrowid))

        conn.execute(
            """
            INSERT INTO generation_logs (
                quiz_id,
                mode,
                model_used,
                validation_status,
                latency_ms,
                raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (quiz_id, mode, model_used, validation_status, latency_ms, raw_json),
        )

        if _table_exists(conn, "quiz_workflow"):
            resolved_src = source_type
            if not resolved_src:
                if mode == "SEED":
                    resolved_src = "seed"
                elif model_used in ("manual-author", "faculty-duplicate"):
                    resolved_src = "manual"
                else:
                    resolved_src = "ai_generated"

            q_code = format_quiz_code(quiz_id) if workflow_status == "published" else None
            conn.execute(
                """
                INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type, published_at)
                VALUES (
                    ?, ?, ?, ?,
                    CASE WHEN ? = 'published' THEN CURRENT_TIMESTAMP ELSE NULL END
                )
                """,
                (quiz_id, workflow_status, q_code, resolved_src, workflow_status),
            )

        if _table_exists(conn, "question_intelligence"):
            has_receipt_cols = _table_exists(conn, "question_audits")
            if not has_receipt_cols:
                _migrate_receipts_schema(conn)
            default_prov = (
                "faculty"
                if model_used in ("manual-author", "faculty-duplicate")
                else ("ai_verified" if mode == "LIVE_LLM" else "ai_draft")
            )
            default_rev = (
                "approved"
                if (workflow_status == "published" or (workflow_status == "bank" and default_prov == "faculty"))
                else "needs_review"
            )
            default_ev_status = "faculty_approved" if default_prov == "faculty" else "evidence_missing"
            for idx, qid in enumerate(inserted_qids):
                meta_q = (
                    intelligence_items[idx]
                    if intelligence_items and idx < len(intelligence_items)
                    else {}
                )
                tags_val = meta_q.get("tags_json")
                if tags_val is None:
                    tags_val = json.dumps(list(meta_q.get("tags") or []))
                style_val = meta_q.get("style_example_ids_json")
                if style_val is None:
                    style_val = json.dumps(list(meta_q.get("style_example_ids") or []))
                conn.execute(
                    """
                    INSERT INTO question_intelligence (
                        question_id, concept, bloom_level, tags_json, provenance,
                        quality_score, review_status, prompt_version, generator_model,
                        source_reference, duplicate_flag, repair_count, style_example_ids_json,
                        evidence_status, audit_verdict, audit_mode, question_style,
                        supersedes_question_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        qid,
                        str(meta_q.get("concept") or validated.topic),
                        str(meta_q.get("bloom_level") or "Understand"),
                        str(tags_val),
                        str(meta_q.get("provenance") or default_prov),
                        meta_q.get("quality_score"),
                        str(meta_q.get("review_status") or default_rev),
                        str(meta_q.get("prompt_version") or "v1"),
                        str(meta_q.get("generator_model") or model_used),
                        str(meta_q.get("source_reference") or ""),
                        meta_q.get("duplicate_flag"),
                        int(meta_q.get("repair_count") or 0),
                        str(style_val),
                        str(meta_q.get("evidence_status") or default_ev_status),
                        meta_q.get("audit_verdict"),
                        meta_q.get("audit_mode"),
                        str(meta_q.get("question_style") or "Conceptual"),
                        meta_q.get("supersedes_question_id"),
                    ),
                )

        if evidence_items and _table_exists(conn, "question_evidence"):
            for idx, qid in enumerate(inserted_qids):
                if idx >= len(evidence_items):
                    continue
                for ev in evidence_items[idx]:
                    cit_val = ev.get("provider_citations_json")
                    if cit_val is None:
                        cit_val = json.dumps(list(ev.get("provider_citations") or []))
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO question_evidence (
                            question_id, chunk_id, evidence_quote, verification_method,
                            support_explanation, provider_citations_json, source_locator
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            qid,
                            int(ev["chunk_id"]),
                            str(ev["evidence_quote"]),
                            str(ev.get("verification_method") or "fuzzy_token"),
                            str(ev.get("support_explanation") or ""),
                            str(cit_val),
                            str(ev.get("source_locator") or ""),
                        ),
                    )
        if _table_exists(conn, "quiz_settings"):
            conn.execute(
                """
                INSERT INTO quiz_settings (quiz_id, hints_enabled, credit_preset, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(quiz_id) DO UPDATE SET
                    hints_enabled = excluded.hints_enabled,
                    credit_preset = excluded.credit_preset,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (quiz_id, 1 if hints_enabled else 0, credit_preset),
            )
        if intelligence_items and _table_exists(conn, "question_misconceptions"):
            for idx, qid in enumerate(inserted_qids):
                if idx >= len(intelligence_items):
                    continue
                misc_items = intelligence_items[idx].get("distractor_misconceptions")
                if misc_items:
                    _upsert_question_misconceptions_conn(
                        conn,
                        qid,
                        validated.questions[idx].correct_option,
                        misc_items,
                    )
        return quiz_id


def _hydrate_quiz_rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw_meta = item.pop("latest_raw_json", None)
        wf_status = item.get("workflow_status") or "published"
        item["workflow_status"] = wf_status
        item["source_type"] = item.get("source_type") or "ai_generated"
        item["quiz_code"] = (
            item.get("wf_quiz_code")
            if item.get("wf_quiz_code")
            else (format_quiz_code(int(item["quiz_id"])) if wf_status == "published" else f"DRAFT-{int(item['quiz_id']):05d}")
        )
        item.pop("wf_quiz_code", None)
        item["description"] = _extract_description_from_raw_json(raw_meta)
        item["created_at_local"] = to_local(item.get("created_at"))
        item["avg_percentage"] = float(item.get("avg_percentage") or 0.0)
        item["hints_enabled"] = bool(item.get("hints_enabled", 1))
        item["credit_preset"] = str(item.get("credit_preset") or "standard")
        results.append(item)
    return results


def get_all_quizzes(
    db_path: str | Path | None = None,
    *,
    statuses: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Return quizzes (newest first) optionally filtered by `quiz_workflow.status`."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        has_wf = _table_exists(conn, "quiz_workflow")
        has_qs = _table_exists(conn, "quiz_settings")
        wf_join = "LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id" if has_wf else ""
        qs_join = "LEFT JOIN quiz_settings AS qset ON qset.quiz_id = q.quiz_id" if has_qs else ""
        wf_select = (
            "COALESCE(qw.status, 'published') AS workflow_status, "
            "qw.quiz_code AS wf_quiz_code, "
            "COALESCE(qw.source_type, 'ai_generated') AS source_type,"
            if has_wf
            else "'published' AS workflow_status, NULL AS wf_quiz_code, 'ai_generated' AS source_type,"
        )
        qs_select = (
            "COALESCE(qset.hints_enabled, 1) AS hints_enabled, "
            "COALESCE(qset.credit_preset, 'standard') AS credit_preset,"
            if has_qs
            else "1 AS hints_enabled, 'standard' AS credit_preset,"
        )
        where_sql = ""
        params: list[Any] = []
        if statuses and has_wf:
            placeholders = ",".join("?" for _ in statuses)
            where_sql = f"WHERE COALESCE(qw.status, 'published') IN ({placeholders})"
            params.extend(statuses)
        rows = conn.execute(
            f"""
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at,
                {wf_select}
                {qs_select}
                COUNT(DISTINCT qs.question_id) AS question_count,
                COUNT(DISTINCT a.attempt_id) AS attempt_count,
                COALESCE(ROUND(AVG(a.percentage), 1), 0.0) AS avg_percentage,
                (
                    SELECT gl.mode
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS generation_mode,
                (
                    SELECT gl.model_used
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS model_used,
                (
                    SELECT gl.validation_status
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS validation_status,
                (
                    SELECT gl.raw_json
                    FROM generation_logs AS gl
                    WHERE gl.quiz_id = q.quiz_id
                    ORDER BY gl.log_id DESC
                    LIMIT 1
                ) AS latest_raw_json
            FROM quizzes AS q
            {wf_join}
            {qs_join}
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN attempts AS a ON a.quiz_id = q.quiz_id
            {where_sql}
            GROUP BY q.quiz_id
            ORDER BY q.quiz_id DESC
            """,
            tuple(params),
        ).fetchall()
        return _hydrate_quiz_rows(rows)


def get_published_quizzes(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return ONLY published quizzes discoverable by students."""
    init_course_brain_db(db_path)
    return get_all_quizzes(db_path=db_path, statuses=("published",))


def get_quiz_with_questions(
    quiz_id: int,
    db_path: str | Path | None = None,
    *,
    published_only: bool = False,
) -> dict[str, Any] | None:
    """Return a quiz dict with ordered `questions`, `quiz_code`, and latest `generation_log`."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        has_wf = _table_exists(conn, "quiz_workflow")
        if has_wf:
            quiz_row = conn.execute(
                """
                SELECT q.quiz_id, q.subject, q.topic, q.difficulty, q.created_at,
                       COALESCE(qw.status, 'published') AS workflow_status,
                       qw.quiz_code AS wf_quiz_code,
                       COALESCE(qw.source_type, 'ai_generated') AS source_type
                FROM quizzes AS q
                LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
                WHERE q.quiz_id = ?
                """,
                (quiz_id,),
            ).fetchone()
        else:
            quiz_row = conn.execute(
                """
                SELECT quiz_id, subject, topic, difficulty, created_at,
                       'published' AS workflow_status, NULL AS wf_quiz_code,
                       'ai_generated' AS source_type
                FROM quizzes
                WHERE quiz_id = ?
                """,
                (quiz_id,),
            ).fetchone()
        if quiz_row is None:
            return None
        if published_only and str(quiz_row["workflow_status"]) != "published":
            return None

        question_rows = conn.execute(
            """
            SELECT
                question_id,
                quiz_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_option,
                explanation
            FROM questions
            WHERE quiz_id = ?
            ORDER BY question_id ASC
            """,
            (quiz_id,),
        ).fetchall()

        log_row = conn.execute(
            """
            SELECT log_id, mode, model_used, validation_status, latency_ms, raw_json, created_at
            FROM generation_logs
            WHERE quiz_id = ?
            ORDER BY log_id DESC
            LIMIT 1
            """,
            (quiz_id,),
        ).fetchone()

        result = dict(quiz_row)
        wf_status = str(result.get("workflow_status") or "published")
        wf_code = result.pop("wf_quiz_code", None)
        result["quiz_code"] = (
            str(wf_code)
            if wf_code
            else (format_quiz_code(int(result["quiz_id"])) if wf_status == "published" else f"DRAFT-{int(result['quiz_id']):05d}")
        )
        result["description"] = _extract_description_from_raw_json(
            log_row["raw_json"] if log_row else None
        )
        result["created_at_local"] = to_local(result.get("created_at"))
        result["questions"] = [dict(r) for r in question_rows]
        result["question_count"] = len(result["questions"])
        result["generation_log"] = dict(log_row) if log_row else None
        if _table_exists(conn, "quiz_settings"):
            srow = conn.execute(
                "SELECT hints_enabled, credit_preset FROM quiz_settings WHERE quiz_id = ?",
                (int(quiz_id),),
            ).fetchone()
            result["hints_enabled"] = bool(srow["hints_enabled"]) if srow else True
            result["credit_preset"] = str(srow["credit_preset"]) if srow else "standard"
        else:
            result["hints_enabled"] = True
            result["credit_preset"] = "standard"
        return result


def duplicate_quiz(quiz_id: int, db_path: str | Path | None = None) -> int:
    """Clone an existing quiz and its questions cleanly without altering the original."""
    existing = get_quiz_with_questions(quiz_id, db_path=db_path)
    if existing is None or not existing["questions"]:
        raise ValueError(f"Quiz #{quiz_id} not found or contains no questions.")

    orig_topic = str(existing["topic"]).strip()
    suffix = " (Copy)"
    new_topic = (
        orig_topic
        if orig_topic.endswith(suffix)
        else f"{orig_topic[: max(1, 100 - len(suffix))]}{suffix}"
    )

    payload = QuizPayload(
        subject=existing["subject"],
        topic=new_topic,
        difficulty=existing["difficulty"],
        questions=[
            {
                "question_text": q["question_text"],
                "option_a": q["option_a"],
                "option_b": q["option_b"],
                "option_c": q["option_c"],
                "option_d": q["option_d"],
                "correct_option": q["correct_option"],
                "explanation": q["explanation"],
            }
            for q in existing["questions"]
        ],
    )
    return save_quiz(
        payload,
        meta={
            "mode": "MOCK_MODE",
            "model_used": "faculty-duplicate",
            "validation_status": "DUPLICATED_VALIDATED",
            "latency_ms": 0,
        },
        db_path=db_path,
        description=str(existing.get("description") or ""),
    )


def delete_quiz(quiz_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a quiz by ID cleanly (cascades to questions, attempts, answers, and logs)."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM quizzes WHERE quiz_id = ?", (quiz_id,))
        return cur.rowcount > 0


def get_question_bank(
    *,
    search: str = "",
    subject: str = "",
    topic: str = "",
    difficulty: str = "",
    review_status: str = "",
    provenance: str = "",
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query stored questions across quizzes/bank containers with supplementary metadata."""
    init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []

    if str(search or "").strip():
        like = f"%{str(search or '').strip()}%"
        clauses.append("(qs.question_text LIKE ? OR qs.explanation LIKE ? OR q.topic LIKE ?)")
        params.extend([like, like, like])
    if str(subject or "").strip() and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(str(subject).strip())
    if str(topic or "").strip() and topic != "All topics":
        clauses.append("q.topic LIKE ?")
        params.append(f"%{str(topic).strip()}%")
    if str(difficulty or "").strip() and difficulty in ("Easy", "Medium"):
        clauses.append("q.difficulty = ?")
        params.append(str(difficulty).strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn(db_path) as conn:
        has_qi = _table_exists(conn, "question_intelligence")
        has_wf = _table_exists(conn, "quiz_workflow")
        has_qe = _table_exists(conn, "question_evidence")

        extra_cols = ""
        extra_joins = ""
        if has_wf:
            extra_joins += " LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id"
            extra_cols += ", COALESCE(qw.status, 'published') AS workflow_status, COALESCE(qw.source_type, 'ai_generated') AS source_type"
        else:
            extra_cols += ", 'published' AS workflow_status, 'ai_generated' AS source_type"

        if has_qi:
            if not _table_exists(conn, "question_audits"):
                _migrate_receipts_schema(conn)
            extra_joins += " LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id"
            extra_cols += (
                ", COALESCE(qi.concept, q.topic) AS concept"
                ", COALESCE(qi.bloom_level, 'Understand') AS bloom_level"
                ", COALESCE(qi.tags_json, '[]') AS tags_json"
                ", COALESCE(qi.provenance, 'faculty') AS provenance"
                ", qi.quality_score AS quality_score"
                ", COALESCE(qi.review_status, 'approved') AS review_status"
                ", qi.source_reference AS source_reference"
                ", qi.duplicate_flag AS duplicate_flag"
                ", qi.generator_model AS generator_model"
                ", COALESCE(qi.repair_count, 0) AS repair_count"
                ", COALESCE(qi.style_example_ids_json, '[]') AS style_example_ids_json"
                ", COALESCE(qi.evidence_status, 'evidence_missing') AS evidence_status"
                ", qi.audit_verdict AS audit_verdict"
                ", qi.audit_mode AS audit_mode"
                ", COALESCE(qi.question_style, 'Conceptual') AS question_style"
                ", qi.supersedes_question_id AS supersedes_question_id"
                ", COALESCE(qi.is_retired, 0) AS is_retired"
            )
            if review_status.strip() and review_status != "All":
                clauses.append("COALESCE(qi.review_status, 'approved') = ?")
                params.append(review_status.strip())
            if provenance.strip() and provenance != "All":
                clauses.append("COALESCE(qi.provenance, 'faculty') = ?")
                params.append(provenance.strip())
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        else:
            extra_cols += (
                ", q.topic AS concept, 'Understand' AS bloom_level, '[]' AS tags_json"
                ", 'faculty' AS provenance, NULL AS quality_score, 'approved' AS review_status"
                ", '' AS source_reference, NULL AS duplicate_flag, '' AS generator_model"
                ", 0 AS repair_count, '[]' AS style_example_ids_json"
                ", 'evidence_missing' AS evidence_status, NULL AS audit_verdict"
                ", NULL AS audit_mode, 'Conceptual' AS question_style, NULL AS supersedes_question_id"
                ", 0 AS is_retired"
            )

        if has_qe:
            extra_cols += (
                ", (SELECT COUNT(*) FROM question_evidence qe WHERE qe.question_id = qs.question_id) AS evidence_count"
                ", (SELECT COUNT(*) FROM attempt_answers aa WHERE aa.question_id = qs.question_id) AS attempt_count"
            )
        else:
            extra_cols += (
                ", 0 AS evidence_count"
                ", (SELECT COUNT(*) FROM attempt_answers aa WHERE aa.question_id = qs.question_id) AS attempt_count"
            )

        rows = conn.execute(
            f"""
            SELECT
                qs.question_id,
                qs.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at,
                qs.question_text,
                qs.option_a,
                qs.option_b,
                qs.option_c,
                qs.option_d,
                qs.correct_option,
                qs.explanation
                {extra_cols}
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            {extra_joins}
            {where_sql}
            ORDER BY qs.question_id DESC
            """,
            tuple(params),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        wf_stat = str(item.get("workflow_status") or "published")
        item["quiz_code"] = (
            format_quiz_code(int(item["quiz_id"]))
            if wf_stat == "published"
            else f"{wf_stat.upper()}-{int(item['quiz_id']):05d}"
        )
        item["created_at_local"] = to_local(item.get("created_at"))
        try:
            item["tags"] = json.loads(str(item.get("tags_json") or "[]"))
        except (json.JSONDecodeError, TypeError):
            item["tags"] = []
        results.append(item)
    return results


def save_attempt(
    quiz_id: int,
    student_name: str,
    answers: dict[int, str | None] | Mapping[int | str, str | None],
    db_path: str | Path | None = None,
    *,
    diagnostics: Mapping[int | str, Mapping[str, Any]] | None = None,
    attempt_origin: str = "live_demo",
    seed_profile: str = "",
) -> int:
    """Score a quiz submission via `scoring.py` and persist attempt + answer + diagnostics atomically."""
    cleaned_name = " ".join(student_name.strip().split())
    if not cleaned_name:
        raise ValueError("Student name cannot be blank.")
    safe_origin = "seeded_demo" if str(attempt_origin).strip().lower() == "seeded_demo" else "live_demo"

    if diagnostics is not None or safe_origin == "seeded_demo":
        init_course_brain_db(db_path)
    else:
        init_db(db_path)
    with get_conn(db_path) as conn:
        quiz_exists = conn.execute(
            "SELECT 1 FROM quizzes WHERE quiz_id = ?",
            (quiz_id,),
        ).fetchone()
        if quiz_exists is None:
            raise ValueError(f"Unknown quiz_id: {quiz_id}.")

        question_rows = conn.execute(
            """
            SELECT
                question_id,
                quiz_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d,
                correct_option,
                explanation
            FROM questions
            WHERE quiz_id = ?
            ORDER BY question_id ASC
            """,
            (quiz_id,),
        ).fetchall()
        questions = [dict(r) for r in question_rows]
        if not questions:
            raise ValueError(f"Quiz {quiz_id} has no questions to score.")

        active_preset = "standard"
        if _table_exists(conn, "quiz_settings"):
            srow = conn.execute(
                "SELECT credit_preset FROM quiz_settings WHERE quiz_id = ?",
                (int(quiz_id),),
            ).fetchone()
            if srow and srow["credit_preset"] in scoring.HINT_CREDIT_PRESETS:
                active_preset = str(srow["credit_preset"])

        score_result, diag_summary = scoring.evaluate_with_diagnostics(
            questions,
            answers,
            diagnostics_by_qid=diagnostics,
            credit_preset=active_preset,
        )

        cursor = conn.execute(
            """
            INSERT INTO attempts (
                quiz_id,
                student_name,
                score,
                total_questions,
                unanswered,
                percentage
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                cleaned_name,
                score_result.score,
                score_result.total,
                score_result.unanswered,
                score_result.percentage,
            ),
        )
        attempt_id = int(cursor.lastrowid)

        conn.executemany(
            """
            INSERT INTO attempt_answers (
                attempt_id,
                question_id,
                selected_option,
                is_correct
            )
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    attempt_id,
                    int(row.question_id),
                    row.selected_option,
                    1 if row.is_correct else 0,
                )
                for row in score_result.per_question
                if row.question_id is not None
            ],
        )

        if diagnostics is not None and _table_exists(conn, "attempt_question_diagnostics"):
            valid_chunk_ids = {
                int(r["chunk_id"])
                for r in conn.execute("SELECT chunk_id FROM source_chunks").fetchall()
            }
            # Read prior timed responses for this student strictly BEFORE inserting current attempt.
            prior_times = [
                float(r["time_seconds"])
                for r in conn.execute(
                    """
                    SELECT aqd.time_seconds
                    FROM attempt_question_diagnostics AS aqd
                    INNER JOIN attempts AS a ON a.attempt_id = aqd.attempt_id
                    WHERE LOWER(a.student_name) = LOWER(?)
                      AND aqd.time_seconds > 0.0
                    """,
                    (cleaned_name,),
                ).fetchall()
            ]
            student_timed_count = len(prior_times)
            student_median_time = float(statistics.median(prior_times)) if prior_times else None

            misc_by_key: dict[tuple[int, str], dict[str, Any]] = {}
            if _table_exists(conn, "question_misconceptions") and questions:
                qids_list = [int(q["question_id"]) for q in questions]
                ph = ",".join("?" for _ in qids_list)
                for mrow in conn.execute(
                    f"""
                    SELECT misconception_id, question_id, option_key, misconception_label, verified
                    FROM question_misconceptions
                    WHERE question_id IN ({ph})
                    """,
                    tuple(qids_list),
                ).fetchall():
                    misc_by_key[(int(mrow["question_id"]), str(mrow["option_key"]))] = dict(mrow)

            review_by_qid = {
                int(row.question_id): row
                for row in score_result.per_question
                if row.question_id is not None
            }

            diag_rows_to_insert: list[tuple[Any, ...]] = []
            for d_item in diag_summary["per_question_diagnostics"]:
                qid_val = d_item.get("question_id")
                if qid_val is None:
                    continue
                qid_int = int(qid_val)
                rev_row = review_by_qid.get(qid_int)
                sel_opt = rev_row.selected_option if rev_row else None
                is_corr = bool(rev_row.is_correct) if rev_row else False
                is_unans = bool(rev_row.is_unanswered) if rev_row else (sel_opt is None)

                matched_misc = (
                    misc_by_key.get((qid_int, sel_opt))
                    if (not is_corr and not is_unans and sel_opt in ("A", "B", "C", "D"))
                    else None
                )
                verified_misc_label = (
                    str(matched_misc["misconception_label"])
                    if (matched_misc and bool(matched_misc.get("verified")))
                    else None
                )
                misc_id_val = int(matched_misc["misconception_id"]) if matched_misc else None
                t_sec = float(d_item.get("time_seconds") or 0.0)
                conf_val = d_item.get("confidence")
                hint_lvl = int(d_item.get("hint_level") or 0)

                err_cls = scoring.classify_answer_signal(
                    is_correct=is_corr,
                    is_unanswered=is_unans,
                    confidence=conf_val,
                    time_seconds=t_sec,
                    hint_level=hint_lvl,
                    verified_misconception_label=verified_misc_label,
                    student_median_time=student_median_time,
                    student_timed_count=student_timed_count,
                )

                raw_cid = d_item.get("evidence_chunk_id")
                safe_cid = int(raw_cid) if (raw_cid is not None and int(raw_cid) in valid_chunk_ids) else None
                diag_rows_to_insert.append(
                    (
                        attempt_id,
                        qid_int,
                        conf_val,
                        t_sec,
                        hint_lvl,
                        float(d_item.get("awarded_credit") or 0.0),
                        active_preset,
                        safe_cid,
                        str(d_item.get("evidence_quote") or "")[:500],
                        str(d_item.get("evidence_locator") or "")[:200],
                        err_cls,
                        misc_id_val,
                    )
                )
            if diag_rows_to_insert:
                conn.executemany(
                    """
                    INSERT INTO attempt_question_diagnostics (
                        attempt_id,
                        question_id,
                        confidence,
                        time_seconds,
                        hint_level,
                        awarded_credit,
                        credit_preset,
                        evidence_chunk_id,
                        evidence_quote,
                        evidence_locator,
                        error_class,
                        misconception_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    diag_rows_to_insert,
                )
        if _table_exists(conn, "attempt_origin"):
            conn.execute(
                """
                INSERT INTO attempt_origin (attempt_id, origin, seed_profile)
                VALUES (?, ?, ?)
                ON CONFLICT(attempt_id) DO UPDATE SET
                    origin = excluded.origin,
                    seed_profile = excluded.seed_profile
                """,
                (attempt_id, safe_origin, str(seed_profile or "")[:120]),
            )
        return attempt_id


def get_all_attempts(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all attempts (newest first) joined with quiz metadata and mastery tiers."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.student_name,
                a.score,
                a.total_questions,
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            ORDER BY a.attempt_id DESC
            """
        ).fetchall()

        origin_map: dict[int, str] = {}
        if _table_exists(conn, "attempt_origin"):
            for orow in conn.execute("SELECT attempt_id, origin FROM attempt_origin").fetchall():
                origin_map[int(orow["attempt_id"])] = str(orow["origin"])

        attempts: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            pct = float(item["percentage"])
            item["tier"] = scoring.get_mastery_tier(pct)
            item["correct"] = int(item["score"])
            item["incorrect"] = max(
                0,
                int(item["total_questions"]) - int(item["score"]) - int(item["unanswered"]),
            )
            item["attempted_at_local"] = to_local(item.get("attempted_at"))
            item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
            item["attempt_origin"] = origin_map.get(int(item["attempt_id"]), "live_demo")
            attempts.append(item)
        return attempts


def get_student_attempts(
    student_name: str,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return stored attempts scoped strictly to one student name (newest first)."""
    cleaned_name = " ".join(student_name.strip().split())
    if not cleaned_name:
        return []
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.student_name,
                a.score,
                a.total_questions,
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.student_name = ?
            ORDER BY a.attempt_id DESC
            """,
            (cleaned_name,),
        ).fetchall()

    attempts: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        pct = float(item["percentage"])
        item["tier"] = scoring.get_mastery_tier(pct)
        item["correct"] = int(item["score"])
        item["incorrect"] = max(
            0,
            int(item["total_questions"]) - int(item["score"]) - int(item["unanswered"]),
        )
        item["attempted_at_local"] = to_local(item.get("attempted_at"))
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        attempts.append(item)
    return attempts


def get_attempt_details(
    attempt_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return full attempt, quiz context, and per-question answer breakdown."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.student_name,
                a.score,
                a.total_questions,
                a.unanswered,
                a.percentage,
                a.attempted_at
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.attempt_id = ?
            """,
            (attempt_id,),
        ).fetchone()
        if row is None:
            return None

        answer_rows = conn.execute(
            """
            SELECT
                qs.question_id,
                qs.question_text,
                qs.option_a,
                qs.option_b,
                qs.option_c,
                qs.option_d,
                qs.correct_option,
                qs.explanation,
                aa.selected_option,
                aa.is_correct
            FROM questions AS qs
            LEFT JOIN attempt_answers AS aa
                ON aa.question_id = qs.question_id AND aa.attempt_id = ?
            WHERE qs.quiz_id = ?
            ORDER BY qs.question_id ASC
            """,
            (attempt_id, int(row["quiz_id"])),
        ).fetchall()

    attempt = dict(row)
    pct = float(attempt["percentage"])
    quiz_id_val = int(row["quiz_id"])

    diag_map: dict[int, dict[str, Any]] = {}
    linked_ev_map: dict[int, dict[str, Any]] = {}
    misc_map: dict[tuple[int, str], dict[str, Any]] = {}
    attempt_origin_val = "live_demo"
    credit_preset = "standard"
    with get_conn(db_path) as conn:
        if _table_exists(conn, "attempt_origin"):
            orow = conn.execute(
                "SELECT origin FROM attempt_origin WHERE attempt_id = ?",
                (attempt_id,),
            ).fetchone()
            if orow and orow["origin"]:
                attempt_origin_val = str(orow["origin"])
        if _table_exists(conn, "quiz_settings"):
            srow = conn.execute(
                "SELECT credit_preset FROM quiz_settings WHERE quiz_id = ?",
                (quiz_id_val,),
            ).fetchone()
            if srow and srow["credit_preset"]:
                credit_preset = str(srow["credit_preset"])
        if _table_exists(conn, "attempt_question_diagnostics"):
            drows = conn.execute(
                """
                SELECT aqd.*, sc.content AS chunk_content, sc.document_id,
                       sd.original_filename AS evidence_filename
                FROM attempt_question_diagnostics AS aqd
                LEFT JOIN source_chunks AS sc ON sc.chunk_id = aqd.evidence_chunk_id
                LEFT JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE aqd.attempt_id = ?
                """,
                (attempt_id,),
            ).fetchall()
            for dr in drows:
                diag_map[int(dr["question_id"])] = dict(dr)
                if dr["credit_preset"]:
                    credit_preset = str(dr["credit_preset"])
        qids = [int(ans["question_id"]) for ans in answer_rows]
        if qids and _table_exists(conn, "question_evidence"):
            placeholders = ",".join("?" for _ in qids)
            erows = conn.execute(
                f"""
                SELECT qe.question_id, qe.chunk_id, qe.evidence_quote, qe.source_locator,
                       sc.source_locator AS chunk_locator, sc.content AS chunk_content,
                       sd.original_filename
                FROM question_evidence AS qe
                INNER JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE qe.question_id IN ({placeholders})
                ORDER BY sc.chunk_index ASC
                """,
                tuple(qids),
            ).fetchall()
            for er in erows:
                linked_ev_map.setdefault(int(er["question_id"]), dict(er))
        if qids and _table_exists(conn, "question_misconceptions"):
            placeholders = ",".join("?" for _ in qids)
            mrows = conn.execute(
                f"""
                SELECT qm.*,
                       sc.source_locator AS chunk_locator,
                       sc.content AS chunk_content,
                       sd.original_filename AS source_filename
                FROM question_misconceptions AS qm
                LEFT JOIN source_chunks AS sc ON sc.chunk_id = qm.supporting_chunk_id
                LEFT JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE qm.question_id IN ({placeholders})
                """,
                tuple(qids),
            ).fetchall()
            for mr in mrows:
                misc_map[(int(mr["question_id"]), str(mr["option_key"]).upper())] = dict(mr)

    has_diagnostics = len(diag_map) > 0
    total_credit = 0.0
    rungs_breakdown = {0: 0, 1: 0, 2: 0, 3: 0}
    per_question: list[dict[str, Any]] = []
    for idx, ans in enumerate(answer_rows, start=1):
        qid = int(ans["question_id"])
        selected = ans["selected_option"]
        is_unanswered = selected is None
        is_correct = bool(ans["is_correct"])
        diag = diag_map.get(qid)
        linked_ev = linked_ev_map.get(qid)
        matched_misc = (
            misc_map.get((qid, str(selected).upper()))
            if (not is_correct and not is_unanswered and selected)
            else None
        )
        misc_verified = bool(matched_misc and int(matched_misc.get("verified") or 0) == 1)
        raw_misc_label = str(matched_misc.get("misconception_label") or "unclassified") if matched_misc else "unclassified"
        effective_misc_label = raw_misc_label if (misc_verified and raw_misc_label != "unclassified") else "unclassified"

        q_entry: dict[str, Any] = {
            "question_number": idx,
            "question_id": qid,
            "question_text": ans["question_text"],
            "option_a": ans["option_a"],
            "option_b": ans["option_b"],
            "option_c": ans["option_c"],
            "option_d": ans["option_d"],
            "selected_option": selected,
            "correct_option": ans["correct_option"],
            "is_correct": is_correct,
            "is_unanswered": is_unanswered,
            "explanation": ans["explanation"],
            "misconception_label": effective_misc_label,
            "misconception_verified": misc_verified and effective_misc_label != "unclassified",
            "misconception_description": (
                str(matched_misc.get("description") or "")
                if (matched_misc and not is_correct and not is_unanswered)
                else ""
            ),
            "misconception_correction": (
                str(matched_misc.get("corrective_explanation") or "")
                if (matched_misc and not is_correct and not is_unanswered)
                else ""
            ),
            "misconception_chunk_id": (
                matched_misc.get("supporting_chunk_id")
                if (matched_misc and matched_misc.get("supporting_chunk_id"))
                else None
            ),
            "misconception_quote": str(matched_misc.get("evidence_quote") or "") if matched_misc else "",
            "misconception_locator": (
                str(matched_misc.get("chunk_locator") or "") if matched_misc else ""
            ),
            "misconception_source_file": (
                str(matched_misc.get("source_filename") or "") if matched_misc else ""
            ),
        }
        ev_quote = ""
        ev_locator = ""
        ev_source = ""
        ev_chunk_id = None
        if diag is not None:
            rung_lvl = int(diag.get("hint_level") or 0)
            conf_val = diag.get("confidence")
            t_sec = float(diag.get("time_seconds") or 0.0)
            awarded = float(diag.get("awarded_credit") or 0.0)
            total_credit += awarded
            rungs_breakdown[rung_lvl] = rungs_breakdown.get(rung_lvl, 0) + 1
            ev_quote = str(diag.get("evidence_quote") or "")
            ev_locator = str(diag.get("evidence_locator") or "")
            ev_source = str(diag.get("evidence_filename") or "")
            ev_chunk_id = diag.get("evidence_chunk_id")
            if not ev_quote and linked_ev is not None:
                ev_quote = str(linked_ev.get("evidence_quote") or "")
                ev_locator = str(linked_ev.get("source_locator") or linked_ev.get("chunk_locator") or "")
                ev_source = str(linked_ev.get("original_filename") or "")
                ev_chunk_id = linked_ev.get("chunk_id")
            stored_err_class = str(diag.get("error_class") or "").strip().lower()
            if not stored_err_class:
                stored_err_class = scoring.classify_answer_signal(
                    is_correct=is_correct,
                    is_unanswered=is_unanswered,
                    confidence=conf_val,
                    time_seconds=t_sec,
                    hint_level=rung_lvl,
                    verified_misconception_label=effective_misc_label if q_entry["misconception_verified"] else None,
                )
            q_entry.update(
                {
                    "hint_level": rung_lvl,
                    "confidence": conf_val,
                    "time_seconds": round(t_sec, 2),
                    "awarded_credit": round(awarded, 2),
                    "evidence_chunk_id": ev_chunk_id,
                    "evidence_quote": ev_quote,
                    "evidence_locator": ev_locator,
                    "evidence_source": ev_source,
                    "error_class": stored_err_class,
                    "error_signal_meta": scoring.get_error_signal_meta(stored_err_class),
                    "next_step_feedback": scoring.build_next_step_feedback(
                        is_correct=is_correct,
                        is_unanswered=is_unanswered,
                        max_rung=rung_lvl,
                        confidence=conf_val,
                        has_evidence=bool(ev_quote),
                    ),
                }
            )
        else:
            fallback_err_class = scoring.classify_answer_signal(
                is_correct=is_correct,
                is_unanswered=is_unanswered,
                confidence=None,
                time_seconds=None,
                verified_misconception_label=effective_misc_label if q_entry["misconception_verified"] else None,
            )
            q_entry["error_class"] = fallback_err_class
            q_entry["error_signal_meta"] = scoring.get_error_signal_meta(fallback_err_class)
            if linked_ev is not None:
                q_entry.update(
                    {
                        "evidence_chunk_id": linked_ev.get("chunk_id"),
                        "evidence_quote": str(linked_ev.get("evidence_quote") or ""),
                        "evidence_locator": str(linked_ev.get("source_locator") or linked_ev.get("chunk_locator") or ""),
                        "evidence_source": str(linked_ev.get("original_filename") or ""),
                    }
                )
        per_question.append(q_entry)

    total_q = int(attempt["total_questions"])
    adj_score = round(total_credit, 2) if has_diagnostics else float(attempt["score"])
    adj_pct = round((adj_score / total_q) * 100.0, 1) if (has_diagnostics and total_q > 0) else pct

    attempt["tier"] = scoring.get_mastery_tier(pct)
    attempt["correct"] = int(attempt["score"])
    attempt["incorrect"] = max(
        0,
        int(attempt["total_questions"]) - int(attempt["score"]) - int(attempt["unanswered"]),
    )
    attempt["attempted_at_local"] = to_local(attempt.get("attempted_at"))
    attempt["quiz_code"] = format_quiz_code(int(attempt["quiz_id"]))
    attempt["attempt_origin"] = attempt_origin_val
    attempt["per_question"] = per_question
    attempt["has_diagnostics"] = has_diagnostics
    attempt["credit_preset"] = credit_preset
    attempt["hint_adjusted_score"] = adj_score
    attempt["hint_adjusted_percentage"] = adj_pct
    attempt["hints_used_questions"] = sum(v for k, v in rungs_breakdown.items() if k >= 1)
    attempt["rungs_breakdown"] = rungs_breakdown
    return attempt


def get_dashboard_stats(db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute high-level KPI metrics across quizzes, questions, and attempts."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        counts = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM attempts) AS total_attempts,
                (SELECT COALESCE(ROUND(AVG(percentage), 1), 0.0) FROM attempts) AS avg_percentage,
                (SELECT COUNT(*) FROM quizzes) AS quizzes_created,
                (SELECT COUNT(*) FROM questions) AS total_questions,
                (SELECT COALESCE(MAX(percentage), 0.0) FROM attempts) AS best_percentage,
                (SELECT COALESCE(MIN(percentage), 0.0) FROM attempts) AS lowest_percentage
            """
        ).fetchone()

        best_subject_row = conn.execute(
            """
            SELECT q.subject, ROUND(AVG(a.percentage), 1) AS avg_pct
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            GROUP BY q.subject
            ORDER BY avg_pct DESC, COUNT(*) DESC, q.subject ASC
            LIMIT 1
            """
        ).fetchone()

    return {
        "total_attempts": int(counts["total_attempts"]),
        "avg_percentage": float(counts["avg_percentage"]),
        "best_subject": best_subject_row["subject"] if best_subject_row else "N/A",
        "best_subject_avg": float(best_subject_row["avg_pct"]) if best_subject_row else 0.0,
        "quizzes_created": int(counts["quizzes_created"]),
        "total_questions": int(counts["total_questions"]),
        "best_percentage": float(counts["best_percentage"]),
        "lowest_percentage": float(counts["lowest_percentage"]),
    }


def get_subject_performance(
    student_name: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Aggregate attempt counts and scores grouped by subject (optionally per student)."""
    init_db(db_path)
    params: tuple[Any, ...] = ()
    where_sql = ""
    if student_name is not None:
        cleaned = " ".join(student_name.strip().split())
        if not cleaned:
            return []
        where_sql = "WHERE a.student_name = ?"
        params = (cleaned,)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                q.subject,
                COUNT(*) AS attempt_count,
                ROUND(AVG(a.percentage), 1) AS avg_percentage,
                ROUND(MAX(a.percentage), 1) AS best_percentage,
                ROUND(MIN(a.percentage), 1) AS lowest_percentage
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            {where_sql}
            GROUP BY q.subject
            ORDER BY avg_percentage DESC, attempt_count DESC, q.subject ASC
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def get_quiz_performance_summary(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Aggregate attempt volume and score spread for every stored quiz."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                COUNT(DISTINCT qs.question_id) AS question_count,
                COUNT(DISTINCT a.attempt_id) AS attempt_count,
                COALESCE(ROUND(AVG(a.percentage), 1), 0.0) AS avg_percentage,
                COALESCE(ROUND(MAX(a.percentage), 1), 0.0) AS highest_percentage,
                COALESCE(ROUND(MIN(a.percentage), 1), 0.0) AS lowest_percentage
            FROM quizzes AS q
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN attempts AS a ON a.quiz_id = q.quiz_id
            GROUP BY q.quiz_id
            ORDER BY attempt_count DESC, q.quiz_id DESC
            """
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def get_incorrect_question_hotspots(
    *,
    subject: str | None = None,
    quiz_id: int | None = None,
    student_name: str | None = None,
    difficulty: str | None = None,
    limit: int = 12,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Aggregate missed/unanswered question counts from stored `attempt_answers`."""
    init_db(db_path)
    clauses = ["aa.is_correct = 0"]
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject)
    if quiz_id is not None:
        clauses.append("q.quiz_id = ?")
        params.append(int(quiz_id))
    if student_name and student_name != "All students":
        clauses.append("a.student_name = ?")
        params.append(student_name)
    if difficulty and difficulty in ("Easy", "Medium"):
        clauses.append("q.difficulty = ?")
        params.append(difficulty)

    where_sql = " AND ".join(clauses)
    bounded = max(1, min(int(limit), 50))
    params.append(bounded)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                qs.question_id,
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                qs.question_text,
                qs.correct_option,
                COUNT(*) AS miss_count,
                SUM(CASE WHEN aa.selected_option IS NULL THEN 1 ELSE 0 END) AS unanswered_count
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN questions AS qs ON qs.question_id = aa.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            WHERE {where_sql}
            GROUP BY qs.question_id
            ORDER BY miss_count DESC, q.quiz_id DESC, qs.question_id ASC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def get_student_summary(student_name: str, db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute summary metrics strictly for one student from stored attempts."""
    init_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    with get_conn(db_path) as conn:
        if _table_exists(conn, "quiz_workflow"):
            quizzes_avail = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM quizzes q
                    LEFT JOIN quiz_workflow qw ON qw.quiz_id = q.quiz_id
                    WHERE COALESCE(qw.status, 'published') = 'published'
                    """
                ).fetchone()[0]
            )
        else:
            quizzes_avail = int(conn.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0])
        if not cleaned:
            return {
                "student_name": "",
                "quizzes_available": quizzes_avail,
                "completed_attempts": 0,
                "avg_percentage": 0.0,
                "best_percentage": 0.0,
                "lowest_percentage": 0.0,
                "best_subject": "N/A",
                "best_subject_avg": 0.0,
                "latest_attempt_id": None,
            }
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS completed_attempts,
                COALESCE(ROUND(AVG(percentage), 1), 0.0) AS avg_percentage,
                COALESCE(ROUND(MAX(percentage), 1), 0.0) AS best_percentage,
                COALESCE(ROUND(MIN(percentage), 1), 0.0) AS lowest_percentage,
                MAX(attempt_id) AS latest_attempt_id
            FROM attempts
            WHERE student_name = ?
            """,
            (cleaned,),
        ).fetchone()
    subj_perf = get_subject_performance(student_name=cleaned, db_path=db_path)
    best_subj = subj_perf[0] if subj_perf else None
    return {
        "student_name": cleaned,
        "quizzes_available": quizzes_avail,
        "completed_attempts": int(agg["completed_attempts"]),
        "avg_percentage": float(agg["avg_percentage"]),
        "best_percentage": float(agg["best_percentage"]),
        "lowest_percentage": float(agg["lowest_percentage"]),
        "best_subject": str(best_subj["subject"]) if best_subj else "N/A",
        "best_subject_avg": float(best_subj["avg_percentage"]) if best_subj else 0.0,
        "latest_attempt_id": int(agg["latest_attempt_id"]) if agg["latest_attempt_id"] else None,
    }


def get_student_revision_topics(
    student_name: str,
    limit: int = 8,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return topics where this specific student missed or left questions unanswered."""
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return []
    init_db(db_path)
    bounded = max(1, min(int(limit), 30))
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                COUNT(*) AS missed_questions
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE a.student_name = ? AND aa.is_correct = 0
            GROUP BY q.quiz_id
            ORDER BY missed_questions DESC, MAX(a.attempt_id) DESC
            LIMIT ?
            """,
            (cleaned, bounded),
        ).fetchall()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["quiz_code"] = format_quiz_code(int(item["quiz_id"]))
        results.append(item)
    return results


def table_counts(db_path: str | Path | None = None) -> dict[str, int]:
    """Return exact row counts for all five core relational SQLite tables."""
    init_db(db_path)
    counts: dict[str, int] = {}
    with get_conn(db_path) as conn:
        for tbl in ALLOWED_TABLES:
            # Table names come strictly from the static ALLOWED_TABLES tuple.
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()
            counts[tbl] = int(row["cnt"])
    return counts


def course_brain_table_counts(db_path: str | Path | None = None) -> dict[str, int]:
    """Return row counts for the Feature 1 supplementary Course Brain & Galaxy tables."""
    init_course_brain_db(db_path)
    counts: dict[str, int] = {}
    with get_conn(db_path) as conn:
        for tbl in COURSE_BRAIN_TABLES:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()
            counts[tbl] = int(row["cnt"])
    return counts


def save_bank_import_container(
    *,
    subject: str,
    topic: str,
    difficulty: str,
    questions: list[dict[str, Any]],
    source_filename: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist validated Question Bank import items inside a `quiz_workflow.status='bank'` container."""
    if not questions:
        raise ValueError("Cannot save an empty Question Bank import container.")
    init_course_brain_db(db_path)
    clean_subj = " ".join(subject.strip().split())[:60]
    clean_topic = " ".join(topic.strip().split())[:100]
    diff = difficulty if difficulty in ("Easy", "Medium") else "Easy"
    raw_meta = json.dumps({"description": f"Question Bank Import from {source_filename}"}, indent=2)

    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO quizzes (subject, topic, difficulty) VALUES (?, ?, ?)",
            (clean_subj, clean_topic, diff),
        )
        quiz_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO generation_logs (quiz_id, mode, model_used, validation_status, latency_ms, raw_json)
            VALUES (?, 'MOCK_MODE', ?, 'BANK_IMPORT_VALIDATED', 0, ?)
            """,
            (quiz_id, f"bank-import:{source_filename}", raw_meta),
        )
        conn.execute(
            """
            INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type)
            VALUES (?, 'bank', NULL, 'bank_import')
            """,
            (quiz_id,),
        )

        question_ids: list[int] = []
        for q in questions:
            q_cur = conn.execute(
                """
                INSERT INTO questions (
                    quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    q["question_text"],
                    q["option_a"],
                    q["option_b"],
                    q["option_c"],
                    q["option_d"],
                    q["correct_option"],
                    q["explanation"],
                ),
            )
            qid = int(q_cur.lastrowid)
            question_ids.append(qid)
            tags_val = json.dumps(list(q.get("tags") or []))
            conn.execute(
                """
                INSERT INTO question_intelligence (
                    question_id, concept, bloom_level, tags_json, provenance,
                    review_status, prompt_version, generator_model, source_reference, duplicate_flag
                ) VALUES (?, ?, ?, ?, ?, ?, 'bank-import', ?, ?, ?)
                """,
                (
                    qid,
                    str(q.get("concept") or q.get("topic") or clean_topic),
                    str(q.get("bloom_level") or "Understand"),
                    tags_val,
                    str(q.get("provenance") or "bank_import"),
                    str(q.get("review_status") or ("needs_review" if q.get("duplicate_flag") else "approved")),
                    str(q.get("generator_model") or f"bank-import:{source_filename}"),
                    str(q.get("source_reference") or source_filename),
                    q.get("duplicate_flag"),
                ),
            )
        return {"quiz_id": quiz_id, "question_ids": question_ids}


def _normalize_for_match(text: str | None) -> str:
    """Normalize whitespace and case for deterministic verbatim-quote verification."""
    return " ".join(str(text or "").split()).lower()


def save_grounded_draft_quiz(
    *,
    subject: str,
    topic: str,
    difficulty: str,
    questions: list[dict[str, Any]],
    mode: str,
    model_used: str,
    validation_status: str,
    latency_ms: int,
    raw_json: str,
    prompt_version: str = "grounded-v2",
    question_style: str = "Conceptual",
    bloom_level: str = "Understand",
    source_type: str = "ai_grounded",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist grounded draft questions, evidence receipts, audits, and provenance events atomically."""
    if not questions:
        raise ValueError("Grounded draft requires at least 1 validated question.")
    valid_src_types = {"ai_generated", "ai_grounded", "manual", "seed", "bank_import", "adaptive"}
    safe_source_type = source_type if source_type in valid_src_types else "ai_grounded"
    init_course_brain_db(db_path)

    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO quizzes (subject, topic, difficulty) VALUES (?, ?, ?)",
            (subject, topic, difficulty),
        )
        quiz_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO generation_logs (quiz_id, mode, model_used, validation_status, latency_ms, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (quiz_id, mode, model_used, validation_status, int(latency_ms), raw_json),
        )
        conn.execute(
            """
            INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type)
            VALUES (?, 'draft', NULL, ?)
            """,
            (quiz_id, safe_source_type),
        )

        qids: list[int] = []
        for q in questions:
            q_cur = conn.execute(
                """
                INSERT INTO questions (
                    quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    q["question_text"],
                    q["option_a"],
                    q["option_b"],
                    q["option_c"],
                    q["option_d"],
                    q["correct_option"],
                    q["explanation"],
                ),
            )
            qid = int(q_cur.lastrowid)
            qids.append(qid)

            audit_history = list(q.get("audit_history") or [])
            latest_audit = audit_history[-1] if audit_history else q.get("audit_report")
            q_score = q.get("quality_score")
            a_verdict = q.get("audit_verdict")
            a_mode = q.get("audit_mode")
            if latest_audit is not None:
                if hasattr(latest_audit, "model_dump"):
                    latest_dict = latest_audit.model_dump()
                else:
                    latest_dict = dict(latest_audit)
                q_score = latest_dict.get("quality_score")
                a_verdict = latest_dict.get("verdict")
                a_mode = latest_dict.get("audit_mode")

            ev_status = str(q.get("evidence_status") or "")
            if not ev_status:
                evs_raw = list(q.get("evidence_refs") or [])
                if not evs_raw:
                    ev_status = "evidence_missing"
                elif any(str(e.get("verification_method") or "") == "exact_substring" for e in evs_raw):
                    ev_status = "evidence_verified"
                else:
                    ev_status = "evidence_failed"

            provenance = str(q.get("provenance") or "")
            if not provenance:
                provenance = (
                    "ai_verified"
                    if (ev_status == "evidence_verified" and a_verdict == "pass")
                    else "ai_draft"
                )
            review_status = str(q.get("review_status") or ("rejected" if a_verdict == "reject" else "needs_review"))
            repair_count = int(q.get("repair_count") or 0)
            style_ids = list(q.get("style_example_ids") or [])

            conn.execute(
                """
                INSERT INTO question_intelligence (
                    question_id, concept, bloom_level, tags_json, provenance,
                    quality_score, review_status, prompt_version, generator_model,
                    source_reference, duplicate_flag, repair_count, style_example_ids_json,
                    evidence_status, audit_verdict, audit_mode, question_style
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qid,
                    str(q.get("concept") or topic),
                    str(q.get("bloom_level") or bloom_level or "Understand"),
                    json.dumps(list(q.get("tags") or [])),
                    provenance,
                    q_score,
                    review_status,
                    str(q.get("prompt_version") or prompt_version),
                    model_used,
                    str(q.get("source_reference") or ""),
                    q.get("duplicate_flag"),
                    repair_count,
                    json.dumps(style_ids),
                    ev_status,
                    a_verdict,
                    a_mode,
                    str(q.get("question_style") or question_style or "Conceptual"),
                ),
            )
            for ev in q.get("evidence_refs", []):
                cits = ev.get("provider_citations_json")
                if cits is None:
                    cits = json.dumps(list(ev.get("provider_citations") or []))
                conn.execute(
                    """
                    INSERT OR IGNORE INTO question_evidence (
                        question_id, chunk_id, evidence_quote, verification_method,
                        support_explanation, provider_citations_json, source_locator
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        qid,
                        int(ev["chunk_id"]),
                        str(ev["evidence_quote"]),
                        str(ev.get("verification_method") or "fuzzy_token"),
                        str(ev.get("support_explanation") or ""),
                        str(cits),
                        str(ev.get("source_locator") or ""),
                    ),
                )

            misc_items = q.get("distractor_misconceptions")
            if misc_items and _table_exists(conn, "question_misconceptions"):
                _upsert_question_misconceptions_conn(
                    conn,
                    qid,
                    str(q["correct_option"]).upper(),
                    misc_items,
                )

            audits_to_store = audit_history or ([q["audit_report"]] if q.get("audit_report") else [])
            for r_idx, rep in enumerate(audits_to_store):
                rep_d = rep.model_dump() if hasattr(rep, "model_dump") else dict(rep)
                conn.execute(
                    """
                    INSERT INTO question_audits (
                        question_id, audit_mode, auditor_model, quality_score, verdict,
                        dimensions_json, deterministic_blockers_json, findings_json,
                        suggested_repair, pass_threshold, revise_threshold, repair_round
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        qid,
                        str(rep_d.get("audit_mode") or "RULE-BASED"),
                        str(rep_d.get("auditor_model") or "rule-based-v1"),
                        float(rep_d.get("quality_score") or 0.0),
                        str(rep_d.get("verdict") or "revise"),
                        json.dumps(rep_d.get("dimensions") or []),
                        json.dumps(rep_d.get("deterministic_blockers") or []),
                        json.dumps(rep_d.get("findings") or []),
                        str(rep_d.get("suggested_repair") or ""),
                        float(rep_d.get("pass_threshold") or 75.0),
                        float(rep_d.get("revise_threshold") or 50.0),
                        int(rep_d.get("repair_round", r_idx)),
                    ),
                )

            conn.execute(
                """
                INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                VALUES (?, ?, 'generated', ?, ?)
                """,
                (
                    qid,
                    quiz_id,
                    model_used,
                    json.dumps(
                        {
                            "mode": mode,
                            "prompt_version": str(q.get("prompt_version") or prompt_version),
                            "style_example_ids": style_ids,
                        }
                    ),
                ),
            )
            conn.execute(
                """
                INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                VALUES (?, ?, 'evidence_checked', 'system', ?)
                """,
                (
                    qid,
                    quiz_id,
                    json.dumps(
                        {
                            "evidence_status": ev_status,
                            "chunk_ids": [int(ev["chunk_id"]) for ev in q.get("evidence_refs", [])],
                        }
                    ),
                ),
            )
            if repair_count > 0:
                conn.execute(
                    """
                    INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                    VALUES (?, ?, 'rewritten', ?, ?)
                    """,
                    (qid, quiz_id, model_used, json.dumps({"repair_count": repair_count})),
                )
            if audits_to_store:
                conn.execute(
                    """
                    INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                    VALUES (?, ?, 'audited', ?, ?)
                    """,
                    (
                        qid,
                        quiz_id,
                        str(a_mode or "RULE-BASED"),
                        json.dumps({"quality_score": q_score, "verdict": a_verdict}),
                    ),
                )
        return {"quiz_id": quiz_id, "question_ids": qids}


def publish_draft_quiz(
    quiz_id: int,
    *,
    actor: str = "faculty",
    db_path: str | Path | None = None,
) -> str:
    """Publish a draft quiz ONLY when all questions satisfy strict validation and faculty approval."""
    init_course_brain_db(db_path)
    quiz = get_quiz_with_questions(quiz_id, db_path=db_path, published_only=False)
    if quiz is None:
        raise ValueError(f"Quiz #{quiz_id} not found.")
    QuizPayload.model_validate(
        {
            "subject": quiz["subject"],
            "topic": quiz["topic"],
            "difficulty": quiz["difficulty"],
            "questions": quiz["questions"],
        }
    )

    with get_conn(db_path) as conn:
        wf_row = conn.execute(
            "SELECT COALESCE(source_type, 'ai_generated') AS source_type FROM quiz_workflow WHERE quiz_id = ?",
            (int(quiz_id),),
        ).fetchone()
        source_type = str(wf_row["source_type"]) if wf_row else "ai_generated"

        intel_rows = conn.execute(
            """
            SELECT qs.question_id,
                   COALESCE(qi.review_status, 'needs_review') AS review_status,
                   COALESCE(qi.evidence_status, 'evidence_missing') AS evidence_status,
                   COALESCE(qi.provenance, 'ai_draft') AS provenance
            FROM questions AS qs
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE qs.quiz_id = ?
            ORDER BY qs.question_id ASC
            """,
            (int(quiz_id),),
        ).fetchall()

        unapproved = [
            f"Q#{r['question_id']} ({r['review_status']})"
            for r in intel_rows
            if str(r["review_status"]) != "approved"
        ]
        if unapproved:
            raise ValueError(
                "Explicit faculty approval is required before publishing: "
                + ", ".join(unapproved[:6])
                + ("..." if len(unapproved) > 6 else "")
            )

        if source_type in ("ai_grounded", "adaptive"):
            unverified = [
                f"Q#{r['question_id']} ({r['evidence_status']})"
                for r in intel_rows
                if str(r["evidence_status"]) not in ("evidence_verified", "faculty_approved")
            ]
            if unverified:
                raise ValueError(
                    "Grounded quiz cannot publish with unverified evidence: "
                    + ", ".join(unverified[:6])
                )

        code = format_quiz_code(quiz_id)
        conn.execute(
            """
            INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type, published_at, updated_at)
            VALUES (?, 'published', ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(quiz_id) DO UPDATE SET
                status = 'published',
                quiz_code = excluded.quiz_code,
                published_at = COALESCE(quiz_workflow.published_at, CURRENT_TIMESTAMP),
                updated_at = CURRENT_TIMESTAMP
            """,
            (int(quiz_id), code, source_type),
        )
        for r in intel_rows:
            conn.execute(
                """
                INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                VALUES (?, ?, 'published', ?, ?)
                """,
                (int(r["question_id"]), int(quiz_id), actor, json.dumps({"quiz_code": code})),
            )
    return code


def detach_rejected_questions(
    quiz_id: int,
    *,
    actor: str = "faculty",
    db_path: str | Path | None = None,
) -> int:
    """Move `rejected` items out of a draft quiz into an isolated non-published archive container.

    Preserves rejected question rows, audit history, and receipt events untouched while
    leaving strictly approved/reviewed items inside the target draft so >=5 approved items
    can publish cleanly. Refuses on already-published quizzes.
    """
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        hdr = conn.execute(
            """
            SELECT q.subject, q.topic, q.difficulty, COALESCE(qw.status, 'draft') AS wf_status
            FROM quizzes AS q
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            WHERE q.quiz_id = ?
            """,
            (int(quiz_id),),
        ).fetchone()
        if hdr is None:
            raise ValueError(f"Quiz #{quiz_id} not found.")
        if str(hdr["wf_status"]) == "published":
            raise ValueError("Cannot detach questions from an already published quiz.")

        rej_rows = conn.execute(
            """
            SELECT qs.question_id
            FROM questions AS qs
            INNER JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE qs.quiz_id = ? AND qi.review_status = 'rejected'
            """,
            (int(quiz_id),),
        ).fetchall()
        if not rej_rows:
            return 0

        cur_hold = conn.execute(
            """
            INSERT INTO quizzes (subject, topic, difficulty)
            VALUES (?, ?, ?)
            """,
            (
                str(hdr["subject"]),
                f"{str(hdr['topic'])[:70]} [Rejected Archive]",
                str(hdr["difficulty"]),
            ),
        )
        hold_qid = int(cur_hold.lastrowid)
        conn.execute(
            """
            INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type)
            VALUES (?, 'archived', ?, 'ai_grounded')
            """,
            (hold_qid, f"REJ-{hold_qid:05d}"),
        )
        moved = 0
        for row in rej_rows:
            qid = int(row["question_id"])
            conn.execute("UPDATE questions SET quiz_id = ? WHERE question_id = ?", (hold_qid, qid))
            conn.execute(
                """
                INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                VALUES (?, ?, 'rejected', ?, ?)
                """,
                (
                    qid,
                    int(quiz_id),
                    actor,
                    json.dumps({"action": "detached_to_rejected_archive", "archive_quiz_id": hold_qid}),
                ),
            )
            moved += 1
        return moved


def update_question_review_status(
    question_id: int,
    review_status: str,
    duplicate_flag: str | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Update question review workflow state (`draft`, `needs_review`, `approved`, `rejected`)."""
    if review_status not in ("draft", "needs_review", "approved", "rejected"):
        raise ValueError(f"Invalid review_status: {review_status}")
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE question_intelligence
            SET review_status = ?, duplicate_flag = ?, updated_at = CURRENT_TIMESTAMP
            WHERE question_id = ?
            """,
            (review_status, duplicate_flag, int(question_id)),
        )
        return cur.rowcount > 0


def get_question_evidence_details(
    question_id: int,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return all attached source chunk receipts and citation metadata for a question."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                qe.question_id,
                qe.chunk_id,
                qe.evidence_quote,
                qe.verification_method,
                qe.support_explanation,
                qe.provider_citations_json,
                qe.source_locator AS receipt_locator,
                qe.created_at,
                sc.document_id,
                sc.page_number,
                sc.section_title,
                sc.source_locator,
                sc.content AS chunk_content,
                sd.original_filename,
                sd.file_type,
                sd.ingestion_status
            FROM question_evidence AS qe
            INNER JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
            INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
            WHERE qe.question_id = ?
            ORDER BY sc.chunk_index ASC
            """,
            (int(question_id),),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        try:
            item["provider_citations"] = json.loads(str(item.get("provider_citations_json") or "[]"))
        except (json.JSONDecodeError, TypeError):
            item["provider_citations"] = []
        out.append(item)
    return out


def get_source_evidence_links(
    document_id: int,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List questions and workflow statuses citing chunks inside `document_id`."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                qe.question_id,
                qe.chunk_id,
                qe.evidence_quote,
                sc.source_locator,
                qs.quiz_id,
                qs.question_text,
                COALESCE(qw.status, 'published') AS workflow_status
            FROM question_evidence AS qe
            INNER JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
            INNER JOIN questions AS qs ON qs.question_id = qe.question_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = qs.quiz_id
            WHERE sc.document_id = ?
            ORDER BY qe.question_id ASC
            """,
            (int(document_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def archive_source_document(document_id: int, db_path: str | Path | None = None) -> bool:
    """Archive a source document without destroying chunks or published question evidence."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "UPDATE source_documents SET ingestion_status = 'archived' WHERE document_id = ?",
            (int(document_id),),
        )
        return cur.rowcount > 0


def detach_draft_evidence_for_document(document_id: int, db_path: str | Path | None = None) -> int:
    """Detach evidence links ONLY from non-published/draft/rejected questions citing this document."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        published_refs = conn.execute(
            """
            SELECT COUNT(*) FROM question_evidence qe
            INNER JOIN source_chunks sc ON sc.chunk_id = qe.chunk_id
            INNER JOIN questions qs ON qs.question_id = qe.question_id
            LEFT JOIN quiz_workflow qw ON qw.quiz_id = qs.quiz_id
            WHERE sc.document_id = ? AND COALESCE(qw.status, 'published') = 'published'
            """,
            (int(document_id),),
        ).fetchone()[0]
        if int(published_refs) > 0:
            raise ValueError(
                f"Cannot detach evidence used by {published_refs} published question(s); archive the source instead."
            )
        cur = conn.execute(
            """
            DELETE FROM question_evidence
            WHERE chunk_id IN (SELECT chunk_id FROM source_chunks WHERE document_id = ?)
            """,
            (int(document_id),),
        )
        return int(cur.rowcount)


def delete_source_document(document_id: int, db_path: str | Path | None = None) -> tuple[bool, str]:
    """Delete an uncited source document; ON DELETE RESTRICT prevents erasing evidence receipts."""
    init_course_brain_db(db_path)
    links = get_source_evidence_links(document_id, db_path=db_path)
    if links:
        pub_cnt = sum(1 for ln in links if ln["workflow_status"] == "published")
        return (
            False,
            f"Deletion blocked: {len(links)} question receipt(s) ({pub_cnt} published) cite this source. "
            "Archive the source document cleanly or detach draft-only evidence links first.",
        )
    try:
        with get_conn(db_path) as conn:
            cur = conn.execute("DELETE FROM source_documents WHERE document_id = ?", (int(document_id),))
            if cur.rowcount == 0:
                return False, f"Source document #{document_id} not found."
        return True, f"Deleted source document #{document_id} and its chunks cleanly."
    except sqlite3.IntegrityError:
        return (
            False,
            "Deletion prevented by ON DELETE RESTRICT because active question evidence cites this document.",
        )


def get_table_preview(
    table: str,
    limit: int = 50,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return up to `limit` newest rows from an allowlisted SQLite table."""
    if table not in _ALL_ALLOWED_TABLE_SET:
        raise ValueError(
            f"Unsupported table '{table}'. Allowed: {list(ALLOWED_TABLES + COURSE_BRAIN_TABLES)}."
        )
    bounded = max(1, min(int(limit), 500))
    init_db(db_path)
    if table in COURSE_BRAIN_TABLES:
        init_course_brain_db(db_path)

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?",
            (bounded,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if table == "chunk_embeddings" and "vector_blob" in d and isinstance(d["vector_blob"], bytes):
                d["vector_blob"] = f"<float32 bytes={len(d['vector_blob'])}>"
            out.append(d)
        return out


def _extract_check_clauses(ddl_text: str) -> list[str]:
    """Extract balanced `CHECK (...)` expressions from a CREATE TABLE statement."""
    clauses: list[str] = []
    for match in re.finditer(r"CHECK\s*\(", ddl_text, flags=re.IGNORECASE):
        depth = 1
        idx = match.end()
        start = idx
        while idx < len(ddl_text) and depth > 0:
            ch = ddl_text[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            idx += 1
        if depth == 0:
            clauses.append(ddl_text[start : idx - 1].strip())
    return clauses


def get_schema_info(
    db_path: str | Path | None = None,
    *,
    include_supplementary: bool = False,
) -> dict[str, dict[str, Any]]:
    """Inspect columns, primary keys, foreign keys, and CHECK constraints for all tables."""
    target = init_db(db_path)
    if include_supplementary:
        init_course_brain_db(target)
    schema: dict[str, dict[str, Any]] = {}
    table_list = (ALLOWED_TABLES + COURSE_BRAIN_TABLES) if include_supplementary else ALLOWED_TABLES
    with get_conn(db_path) as conn:
        for tbl in table_list:
            col_rows = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            fk_rows = conn.execute(f"PRAGMA foreign_key_list({tbl})").fetchall()
            ddl_row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                (tbl,),
            ).fetchone()
            ddl_text = str(ddl_row["sql"]) if ddl_row and ddl_row["sql"] else ""

            columns = [
                {
                    "name": c["name"],
                    "type": c["type"],
                    "notnull": bool(c["notnull"]),
                    "default": c["dflt_value"],
                    "pk": int(c["pk"]),
                }
                for c in col_rows
            ]
            primary_key = [
                c["name"]
                for c in sorted(columns, key=lambda col: col["pk"])
                if c["pk"] > 0
            ]
            foreign_keys = [
                {
                    "from": fk["from"],
                    "to_table": fk["table"],
                    "to_column": fk["to"],
                    "on_delete": fk["on_delete"],
                }
                for fk in fk_rows
            ]
            schema[tbl] = {
                "columns": columns,
                "primary_key": primary_key,
                "foreign_keys": foreign_keys,
                "checks": _extract_check_clauses(ddl_text),
                "ddl": ddl_text,
            }
    return schema


# ---------------------------------------------------------------------------
# Feature 2 — Receipts, Auditing, Approval & Versioned Revisions APIs
# ---------------------------------------------------------------------------


def record_receipt_event(
    question_id: int,
    event_type: str,
    *,
    quiz_id: int | None = None,
    actor: str = "system",
    detail: Mapping[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> int:
    """Append an immutable provenance/approval event to `question_receipt_events`."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        resolved_quiz_id = quiz_id
        if resolved_quiz_id is None:
            row = conn.execute(
                "SELECT quiz_id FROM questions WHERE question_id = ?",
                (int(question_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"Question #{question_id} not found.")
            resolved_quiz_id = int(row["quiz_id"])
        cur = conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (int(question_id), int(resolved_quiz_id), event_type, str(actor or "system"), json.dumps(dict(detail or {}))),
        )
        return int(cur.lastrowid)


def approve_question(
    question_id: int,
    *,
    actor: str = "faculty",
    allow_unverified: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Explicitly approve a verified question for publishing/bank promotion."""
    init_course_brain_db(db_path)
    from schemas import MCQItem

    with get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT qs.*, q.subject, q.topic, q.difficulty,
                   COALESCE(qw.source_type, 'ai_generated') AS source_type,
                   COALESCE(qi.evidence_status, 'evidence_missing') AS evidence_status,
                   COALESCE(qi.provenance, 'ai_draft') AS provenance,
                   COALESCE(qi.review_status, 'needs_review') AS review_status
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = qs.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE qs.question_id = ?
            """,
            (int(question_id),),
        ).fetchone()
        if row is None:
            raise ValueError(f"Question #{question_id} not found.")

        MCQItem.model_validate(dict(row))

        ev_rows = conn.execute(
            "SELECT chunk_id, evidence_quote, verification_method FROM question_evidence WHERE question_id = ?",
            (int(question_id),),
        ).fetchall()
        has_exact_verified = any(str(e["verification_method"]) == "exact_substring" for e in ev_rows)
        requires_verified_receipt = str(row["source_type"]) in ("ai_grounded", "adaptive") or len(ev_rows) > 0

        if requires_verified_receipt and not has_exact_verified and not allow_unverified:
            raise ValueError(
                f"Cannot approve Q#{question_id}: attached evidence quote could not be verified as an exact substring of its source chunk."
            )

        new_ev_status = (
            "faculty_approved"
            if (has_exact_verified or str(row["provenance"]) == "faculty" or allow_unverified)
            else str(row["evidence_status"])
        )
        new_prov = "ai_verified" if has_exact_verified and str(row["provenance"]) == "ai_draft" else str(row["provenance"])
        conn.execute(
            """
            UPDATE question_intelligence
            SET review_status = 'approved',
                evidence_status = ?,
                provenance = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE question_id = ?
            """,
            (new_ev_status, new_prov, int(question_id)),
        )
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'approved', ?, ?)
            """,
            (
                int(question_id),
                int(row["quiz_id"]),
                str(actor or "faculty"),
                json.dumps({"evidence_status": new_ev_status, "has_verified_quote": has_exact_verified}),
            ),
        )
        if _table_exists(conn, "galaxy_coverage_events"):
            doc_row = conn.execute(
                """
                SELECT sc.document_id, COALESCE(qi.concept, q.topic) AS concept, q.subject
                FROM questions AS qs
                INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
                LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
                LEFT JOIN question_evidence AS qe ON qe.question_id = qs.question_id
                LEFT JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
                WHERE qs.question_id = ?
                LIMIT 1
                """,
                (int(question_id),),
            ).fetchone()
            if doc_row is not None:
                conn.execute(
                    """
                    INSERT INTO galaxy_coverage_events (question_id, subject, concept, source_document_id, action, actor)
                    VALUES (?, ?, ?, ?, 'approved_coverage', ?)
                    """,
                    (
                        int(question_id),
                        str(doc_row["subject"]),
                        str(doc_row["concept"]),
                        doc_row["document_id"],
                        str(actor or "faculty"),
                    ),
                )
        return {
            "question_id": int(question_id),
            "quiz_id": int(row["quiz_id"]),
            "review_status": "approved",
            "evidence_status": new_ev_status,
        }


def reject_question(
    question_id: int,
    *,
    reason: str = "",
    actor: str = "faculty",
    db_path: str | Path | None = None,
) -> bool:
    """Mark a candidate question rejected and log an audit trail event."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT quiz_id FROM questions WHERE question_id = ?",
            (int(question_id),),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            """
            UPDATE question_intelligence
            SET review_status = 'rejected',
                updated_at = CURRENT_TIMESTAMP
            WHERE question_id = ?
            """,
            (int(question_id),),
        )
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'rejected', ?, ?)
            """,
            (int(question_id), int(row["quiz_id"]), str(actor or "faculty"), json.dumps({"reason": reason[:300]})),
        )
    return True


def update_candidate_after_rewrite(
    question_id: int,
    *,
    updated_question: Mapping[str, Any],
    evidence_refs: list[Mapping[str, Any]],
    evidence_status: str,
    audit_report: Any,
    duplicate_flag: str | None = None,
    actor: str = "rewriter",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist ONE controlled rewrite onto an unattempted draft question and re-record audit + receipt."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT qs.quiz_id,
                   COALESCE(qw.status, 'published') AS workflow_status,
                   COALESCE(qi.repair_count, 0) AS repair_count,
                   (SELECT COUNT(*) FROM attempt_answers aa WHERE aa.question_id = qs.question_id) AS attempt_count
            FROM questions AS qs
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = qs.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE qs.question_id = ?
            """,
            (int(question_id),),
        ).fetchone()
        if row is None:
            raise ValueError(f"Question #{question_id} not found.")
        if str(row["workflow_status"]) == "published" or int(row["attempt_count"]) > 0:
            raise ValueError("Cannot rewrite a published or attempted question in place.")
        current_repairs = int(row["repair_count"])
        if current_repairs >= 1:
            raise ValueError("Controlled repair limit (1 rewrite) already reached for this candidate.")

        new_repair_count = current_repairs + 1
        rep_d = audit_report.model_dump() if hasattr(audit_report, "model_dump") else dict(audit_report)
        a_score = float(rep_d.get("quality_score") or 0.0)
        a_verdict = str(rep_d.get("verdict") or "revise")
        a_mode = str(rep_d.get("audit_mode") or "RULE-BASED")
        new_review_status = "rejected" if a_verdict == "reject" else "needs_review"
        new_prov = "ai_verified" if (evidence_status == "evidence_verified" and a_verdict == "pass") else "ai_draft"

        conn.execute(
            """
            UPDATE questions
            SET question_text = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
                correct_option = ?, explanation = ?
            WHERE question_id = ?
            """,
            (
                str(updated_question["question_text"]),
                str(updated_question["option_a"]),
                str(updated_question["option_b"]),
                str(updated_question["option_c"]),
                str(updated_question["option_d"]),
                str(updated_question["correct_option"]),
                str(updated_question["explanation"]),
                int(question_id),
            ),
        )
        conn.execute(
            """
            UPDATE question_intelligence
            SET repair_count = ?,
                evidence_status = ?,
                quality_score = ?,
                audit_verdict = ?,
                audit_mode = ?,
                provenance = ?,
                review_status = ?,
                duplicate_flag = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE question_id = ?
            """,
            (
                new_repair_count,
                evidence_status,
                a_score,
                a_verdict,
                a_mode,
                new_prov,
                new_review_status,
                duplicate_flag,
                int(question_id),
            ),
        )
        conn.execute("DELETE FROM question_evidence WHERE question_id = ?", (int(question_id),))
        for ev in evidence_refs:
            cit_val = ev.get("provider_citations_json")
            if cit_val is None:
                cit_val = json.dumps(list(ev.get("provider_citations") or []))
            conn.execute(
                """
                INSERT OR IGNORE INTO question_evidence (
                    question_id, chunk_id, evidence_quote, verification_method,
                    support_explanation, provider_citations_json, source_locator
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(question_id),
                    int(ev["chunk_id"]),
                    str(ev["evidence_quote"]),
                    str(ev.get("verification_method") or "fuzzy_token"),
                    str(ev.get("support_explanation") or ""),
                    str(cit_val),
                    str(ev.get("source_locator") or ""),
                ),
            )
        conn.execute(
            """
            INSERT INTO question_audits (
                question_id, audit_mode, auditor_model, quality_score, verdict,
                dimensions_json, deterministic_blockers_json, findings_json,
                suggested_repair, pass_threshold, revise_threshold, repair_round
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(question_id),
                a_mode,
                str(rep_d.get("auditor_model") or "rule-based-v1"),
                a_score,
                a_verdict,
                json.dumps(rep_d.get("dimensions") or []),
                json.dumps(rep_d.get("deterministic_blockers") or []),
                json.dumps(rep_d.get("findings") or []),
                str(rep_d.get("suggested_repair") or ""),
                float(rep_d.get("pass_threshold") or 75.0),
                float(rep_d.get("revise_threshold") or 50.0),
                new_repair_count,
            ),
        )
        quiz_id = int(row["quiz_id"])
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'rewritten', ?, ?)
            """,
            (
                int(question_id),
                quiz_id,
                str(actor or "rewriter"),
                json.dumps({"repair_count": new_repair_count, "evidence_status": evidence_status}),
            ),
        )
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'audited', ?, ?)
            """,
            (
                int(question_id),
                quiz_id,
                a_mode,
                json.dumps({"quality_score": a_score, "verdict": a_verdict, "repair_round": new_repair_count}),
            ),
        )
        return {
            "question_id": int(question_id),
            "quiz_id": quiz_id,
            "repair_count": new_repair_count,
            "evidence_status": evidence_status,
            "audit_verdict": a_verdict,
            "quality_score": a_score,
            "review_status": new_review_status,
        }


def edit_question_versioned(
    question_id: int,
    *,
    question_text: str,
    option_a: str,
    option_b: str,
    option_c: str,
    option_d: str,
    correct_option: str,
    explanation: str,
    concept: str = "",
    bloom_level: str = "Understand",
    question_style: str = "Conceptual",
    evidence_quote: str | None = None,
    chunk_id: int | None = None,
    support_explanation: str = "",
    approve_after: bool = False,
    actor: str = "faculty",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Edit a draft question in place OR clone an immutable version when published/attempted."""
    init_course_brain_db(db_path)
    from schemas import MCQItem

    validated = MCQItem.model_validate(
        {
            "question_text": question_text,
            "option_a": option_a,
            "option_b": option_b,
            "option_c": option_c,
            "option_d": option_d,
            "correct_option": correct_option,
            "explanation": explanation,
        }
    )

    with get_conn(db_path) as conn:
        orig = conn.execute(
            """
            SELECT qs.*, q.subject, q.topic, q.difficulty,
                   COALESCE(qw.status, 'published') AS workflow_status,
                   COALESCE(qw.source_type, 'ai_generated') AS source_type,
                   COALESCE(qi.concept, q.topic) AS orig_concept,
                   COALESCE(qi.bloom_level, 'Understand') AS orig_bloom,
                   COALESCE(qi.tags_json, '[]') AS tags_json,
                   COALESCE(qi.provenance, 'faculty') AS orig_provenance,
                   COALESCE(qi.question_style, 'Conceptual') AS orig_style,
                   COALESCE(qi.evidence_status, 'evidence_missing') AS orig_ev_status,
                   COALESCE(qi.style_example_ids_json, '[]') AS style_example_ids_json,
                   (SELECT COUNT(*) FROM attempt_answers aa WHERE aa.question_id = qs.question_id) AS attempt_count
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = qs.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE qs.question_id = ?
            """,
            (int(question_id),),
        ).fetchone()
        if orig is None:
            raise ValueError(f"Question #{question_id} not found.")

        existing_ev = conn.execute(
            """
            SELECT chunk_id, evidence_quote, verification_method, support_explanation,
                   provider_citations_json, source_locator
            FROM question_evidence
            WHERE question_id = ?
            ORDER BY chunk_id ASC
            """,
            (int(question_id),),
        ).fetchall()

        chosen_chunk_id = chunk_id if chunk_id is not None else (int(existing_ev[0]["chunk_id"]) if existing_ev else None)
        chosen_quote = (
            evidence_quote.strip()
            if evidence_quote is not None
            else (str(existing_ev[0]["evidence_quote"]) if existing_ev else "")
        )
        chosen_support = support_explanation or (str(existing_ev[0]["support_explanation"]) if existing_ev else "")
        chosen_locator = str(existing_ev[0]["source_locator"]) if existing_ev else ""

        verified_quote = False
        new_method = "fuzzy_token"
        new_ev_status = str(orig["orig_ev_status"])
        if chosen_chunk_id is not None and chosen_quote:
            chunk_row = conn.execute(
                "SELECT content, source_locator FROM source_chunks WHERE chunk_id = ?",
                (int(chosen_chunk_id),),
            ).fetchone()
            if chunk_row is not None:
                chosen_locator = chosen_locator or str(chunk_row["source_locator"] or "")
                if _normalize_for_match(chosen_quote) in _normalize_for_match(chunk_row["content"]):
                    verified_quote = True
                    new_method = "exact_substring"
                    new_ev_status = "faculty_approved" if approve_after else "evidence_verified"
                else:
                    new_method = "fuzzy_token"
                    new_ev_status = "evidence_failed"
            else:
                new_ev_status = "evidence_missing"
        elif str(orig["source_type"]) == "ai_grounded":
            new_ev_status = "evidence_missing"
        elif str(orig["orig_provenance"]) == "faculty" or str(orig["source_type"]) in ("manual", "bank_import"):
            new_ev_status = "faculty_approved" if approve_after else str(orig["orig_ev_status"])

        if approve_after and str(orig["source_type"]) == "ai_grounded" and not verified_quote:
            raise ValueError(
                "Cannot approve edited grounded question until its evidence quote is a verified exact substring of the cited source chunk."
            )

        is_immutable = str(orig["workflow_status"]) != "draft" or int(orig["attempt_count"]) > 0
        final_concept = concept.strip() or str(orig["orig_concept"])
        final_bloom = bloom_level or str(orig["orig_bloom"])
        final_style = question_style or str(orig["orig_style"])
        new_review_status = "approved" if approve_after else "needs_review"

        if not is_immutable:
            conn.execute(
                """
                UPDATE questions
                SET question_text = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
                    correct_option = ?, explanation = ?
                WHERE question_id = ?
                """,
                (
                    validated.question_text,
                    validated.option_a,
                    validated.option_b,
                    validated.option_c,
                    validated.option_d,
                    validated.correct_option,
                    validated.explanation,
                    int(question_id),
                ),
            )
            new_prov = str(orig["orig_provenance"])
            if not approve_after and not verified_quote:
                new_prov = "ai_draft" if str(orig["orig_provenance"]) == "ai_verified" else str(orig["orig_provenance"])
            conn.execute(
                """
                UPDATE question_intelligence
                SET concept = ?, bloom_level = ?, question_style = ?,
                    evidence_status = ?, review_status = ?, provenance = ?,
                    audit_verdict = CASE WHEN ? THEN audit_verdict ELSE NULL END,
                    quality_score = CASE WHEN ? THEN quality_score ELSE NULL END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE question_id = ?
                """,
                (
                    final_concept,
                    final_bloom,
                    final_style,
                    new_ev_status,
                    new_review_status,
                    new_prov,
                    1 if approve_after else 0,
                    1 if approve_after else 0,
                    int(question_id),
                ),
            )
            if chosen_chunk_id is not None and chosen_quote:
                conn.execute("DELETE FROM question_evidence WHERE question_id = ?", (int(question_id),))
                conn.execute(
                    """
                    INSERT INTO question_evidence (
                        question_id, chunk_id, evidence_quote, verification_method,
                        support_explanation, source_locator
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(question_id),
                        int(chosen_chunk_id),
                        chosen_quote,
                        new_method,
                        chosen_support,
                        chosen_locator,
                    ),
                )
            quiz_id = int(orig["quiz_id"])
            conn.execute(
                """
                INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                VALUES (?, ?, 'faculty_edited', ?, ?)
                """,
                (int(question_id), quiz_id, str(actor), json.dumps({"in_place": True, "evidence_status": new_ev_status})),
            )
            if approve_after:
                conn.execute(
                    """
                    INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
                    VALUES (?, ?, 'approved', ?, ?)
                    """,
                    (int(question_id), quiz_id, str(actor), json.dumps({"via": "edit_then_approve"})),
                )
            return {
                "action": "updated_in_place",
                "question_id": int(question_id),
                "quiz_id": quiz_id,
                "supersedes_question_id": None,
                "evidence_status": new_ev_status,
                "review_status": new_review_status,
            }

        # Immutable historical/published clone path: never mutate attempted or published rows!
        target_wf_status = "bank" if new_review_status == "approved" else "draft"
        target_src_type = str(orig["source_type"]) if str(orig["source_type"]) != "seed" else "bank_import"
        rev_quiz_cur = conn.execute(
            "INSERT INTO quizzes (subject, topic, difficulty) VALUES (?, ?, ?)",
            (str(orig["subject"]), str(orig["topic"]), str(orig["difficulty"])),
        )
        new_quiz_id = int(rev_quiz_cur.lastrowid)
        conn.execute(
            """
            INSERT INTO generation_logs (quiz_id, mode, model_used, validation_status, latency_ms, raw_json)
            VALUES (?, 'MOCK_MODE', 'faculty-revision', 'VALIDATED', 0, ?)
            """,
            (new_quiz_id, json.dumps({"supersedes_question_id": int(question_id), "actor": actor})),
        )
        conn.execute(
            """
            INSERT INTO quiz_workflow (quiz_id, status, quiz_code, source_type)
            VALUES (?, ?, NULL, ?)
            """,
            (new_quiz_id, target_wf_status, target_src_type),
        )
        q_cur = conn.execute(
            """
            INSERT INTO questions (
                quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option, explanation
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_quiz_id,
                validated.question_text,
                validated.option_a,
                validated.option_b,
                validated.option_c,
                validated.option_d,
                validated.correct_option,
                validated.explanation,
            ),
        )
        new_qid = int(q_cur.lastrowid)
        conn.execute(
            """
            INSERT INTO question_intelligence (
                question_id, concept, bloom_level, tags_json, provenance,
                quality_score, review_status, prompt_version, generator_model,
                source_reference, style_example_ids_json, evidence_status,
                question_style, supersedes_question_id
            ) VALUES (?, ?, ?, ?, 'faculty', NULL, ?, 'revision-v1', 'faculty-revision', ?, ?, ?, ?, ?)
            """,
            (
                new_qid,
                final_concept,
                final_bloom,
                str(orig["tags_json"]),
                new_review_status,
                f"Supersedes Q#{int(question_id)}",
                str(orig["style_example_ids_json"]),
                new_ev_status,
                final_style,
                int(question_id),
            ),
        )
        if chosen_chunk_id is not None and chosen_quote:
            conn.execute(
                """
                INSERT INTO question_evidence (
                    question_id, chunk_id, evidence_quote, verification_method,
                    support_explanation, source_locator
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    new_qid,
                    int(chosen_chunk_id),
                    chosen_quote,
                    new_method,
                    chosen_support,
                    chosen_locator,
                ),
            )
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'cloned_version', ?, ?)
            """,
            (
                new_qid,
                new_quiz_id,
                str(actor),
                json.dumps({"supersedes_question_id": int(question_id), "reason": "immutable_history_preservation"}),
            ),
        )
        conn.execute(
            """
            INSERT INTO question_receipt_events (question_id, quiz_id, event_type, actor, detail_json)
            VALUES (?, ?, 'cloned_version', ?, ?)
            """,
            (
                int(question_id),
                int(orig["quiz_id"]),
                str(actor),
                json.dumps({"superseded_by_question_id": new_qid}),
            ),
        )
        if approve_after and _table_exists(conn, "galaxy_coverage_events"):
            doc_id_ev = None
            if chosen_chunk_id is not None:
                d_row = conn.execute(
                    "SELECT document_id FROM source_chunks WHERE chunk_id = ?",
                    (int(chosen_chunk_id),),
                ).fetchone()
                if d_row is not None:
                    doc_id_ev = int(d_row["document_id"])
            conn.execute(
                """
                INSERT INTO galaxy_coverage_events (question_id, subject, concept, source_document_id, action, actor)
                VALUES (?, ?, ?, ?, 'approved_revision', ?)
                """,
                (new_qid, str(orig["subject"]), final_concept, doc_id_ev, str(actor)),
            )
        return {
            "action": "cloned",
            "question_id": new_qid,
            "quiz_id": new_quiz_id,
            "supersedes_question_id": int(question_id),
            "evidence_status": new_ev_status,
            "review_status": new_review_status,
        }


def get_receipts_queue(
    *,
    quiz_id: int | None = None,
    review_status: str = "All",
    evidence_status: str = "All",
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return questions enriched with Receipt state, latest AuditReport, and source chunk context."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if quiz_id is not None:
        clauses.append("qs.quiz_id = ?")
        params.append(int(quiz_id))
    if review_status and review_status != "All":
        clauses.append("COALESCE(qi.review_status, 'needs_review') = ?")
        params.append(review_status)
    if evidence_status and evidence_status != "All":
        clauses.append("COALESCE(qi.evidence_status, 'evidence_missing') = ?")
        params.append(evidence_status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                qs.*,
                q.subject,
                q.topic,
                q.difficulty,
                q.created_at AS quiz_created_at,
                COALESCE(qw.status, 'published') AS workflow_status,
                COALESCE(qw.source_type, 'ai_generated') AS source_type,
                qw.quiz_code AS wf_quiz_code,
                COALESCE(qi.concept, q.topic) AS concept,
                COALESCE(qi.bloom_level, 'Understand') AS bloom_level,
                COALESCE(qi.tags_json, '[]') AS tags_json,
                COALESCE(qi.provenance, 'ai_draft') AS provenance,
                qi.quality_score,
                COALESCE(qi.review_status, 'needs_review') AS review_status,
                COALESCE(qi.prompt_version, 'v1') AS prompt_version,
                COALESCE(qi.generator_model, '') AS generator_model,
                COALESCE(qi.source_reference, '') AS source_reference,
                qi.duplicate_flag,
                COALESCE(qi.repair_count, 0) AS repair_count,
                COALESCE(qi.style_example_ids_json, '[]') AS style_example_ids_json,
                COALESCE(qi.evidence_status, 'evidence_missing') AS evidence_status,
                qi.audit_verdict,
                qi.audit_mode,
                COALESCE(qi.question_style, 'Conceptual') AS question_style,
                qi.supersedes_question_id,
                (SELECT COUNT(*) FROM attempt_answers aa WHERE aa.question_id = qs.question_id) AS attempt_count
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            {where_sql}
            ORDER BY qs.quiz_id DESC, qs.question_id ASC
            """,
            tuple(params),
        ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            qid = int(item["question_id"])
            try:
                item["tags"] = json.loads(str(item.get("tags_json") or "[]"))
            except (json.JSONDecodeError, TypeError):
                item["tags"] = []
            try:
                item["style_example_ids"] = json.loads(str(item.get("style_example_ids_json") or "[]"))
            except (json.JSONDecodeError, TypeError):
                item["style_example_ids"] = []

            ev_rows = conn.execute(
                """
                SELECT
                    qe.*,
                    sc.document_id,
                    sc.page_number,
                    sc.section_title,
                    sc.source_locator AS chunk_locator,
                    sc.content AS chunk_content,
                    sd.original_filename,
                    sd.file_type,
                    sd.ingestion_status
                FROM question_evidence AS qe
                INNER JOIN source_chunks AS sc ON sc.chunk_id = qe.chunk_id
                INNER JOIN source_documents AS sd ON sd.document_id = sc.document_id
                WHERE qe.question_id = ?
                ORDER BY sc.chunk_index ASC
                """,
                (qid,),
            ).fetchall()
            ev_list: list[dict[str, Any]] = []
            for ev in ev_rows:
                ev_d = dict(ev)
                try:
                    ev_d["provider_citations"] = json.loads(str(ev_d.get("provider_citations_json") or "[]"))
                except (json.JSONDecodeError, TypeError):
                    ev_d["provider_citations"] = []
                ev_list.append(ev_d)
            item["evidence_list"] = ev_list

            audit_row = conn.execute(
                """
                SELECT * FROM question_audits
                WHERE question_id = ?
                ORDER BY audit_id DESC
                LIMIT 1
                """,
                (qid,),
            ).fetchone()
            if audit_row is not None:
                a_d = dict(audit_row)
                for src_k, dst_k in (
                    ("dimensions_json", "dimensions"),
                    ("deterministic_blockers_json", "deterministic_blockers"),
                    ("findings_json", "findings"),
                ):
                    try:
                        a_d[dst_k] = json.loads(str(a_d.get(src_k) or "[]"))
                    except (json.JSONDecodeError, TypeError):
                        a_d[dst_k] = []
                item["latest_audit"] = a_d
            else:
                item["latest_audit"] = None

            if _table_exists(conn, "question_misconceptions"):
                mrows = conn.execute(
                    """
                    SELECT qm.*, sc.source_locator AS chunk_locator
                    FROM question_misconceptions AS qm
                    LEFT JOIN source_chunks AS sc ON sc.chunk_id = qm.supporting_chunk_id
                    WHERE qm.question_id = ?
                    ORDER BY qm.option_key ASC
                    """,
                    (qid,),
                ).fetchall()
                item["misconceptions"] = [
                    {**dict(mr), "verified": bool(mr["verified"])} for mr in mrows
                ]
            else:
                item["misconceptions"] = []
            results.append(item)
    return results


def get_question_receipt_detail(
    question_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return full receipt details, audit history, style examples, and event timeline for one question."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT quiz_id FROM questions WHERE question_id = ?", (int(question_id),)).fetchone()
        if row is None:
            return None
        quiz_id = int(row["quiz_id"])
    queue = get_receipts_queue(quiz_id=quiz_id, db_path=db_path)
    target = next((item for item in queue if int(item["question_id"]) == int(question_id)), None)
    if target is None:
        return None
    with get_conn(db_path) as conn:
        audits = conn.execute(
            "SELECT * FROM question_audits WHERE question_id = ? ORDER BY audit_id ASC",
            (int(question_id),),
        ).fetchall()
        audit_hist: list[dict[str, Any]] = []
        for a in audits:
            ad = dict(a)
            for src_k, dst_k in (
                ("dimensions_json", "dimensions"),
                ("deterministic_blockers_json", "deterministic_blockers"),
                ("findings_json", "findings"),
            ):
                try:
                    ad[dst_k] = json.loads(str(ad.get(src_k) or "[]"))
                except (json.JSONDecodeError, TypeError):
                    ad[dst_k] = []
            audit_hist.append(ad)
        target["audit_history"] = audit_hist
        style_ids = list(target.get("style_example_ids") or [])
        if style_ids:
            placeholders = ",".join("?" for _ in style_ids)
            srows = conn.execute(
                f"""
                SELECT qs.question_id, qs.question_text, q.subject, q.topic, q.difficulty
                FROM questions qs
                INNER JOIN quizzes q ON q.quiz_id = qs.quiz_id
                WHERE qs.question_id IN ({placeholders})
                """,
                tuple(style_ids),
            ).fetchall()
            target["style_examples"] = [dict(sr) for sr in srows]
        else:
            target["style_examples"] = []
    target["events"] = get_receipt_events(question_id=question_id, db_path=db_path)
    return target


def get_receipt_events(
    *,
    quiz_id: int | None = None,
    question_id: int | None = None,
    limit: int = 100,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return provenance and approval timeline events ordered newest first."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if quiz_id is not None:
        clauses.append("quiz_id = ?")
        params.append(int(quiz_id))
    if question_id is not None:
        clauses.append("question_id = ?")
        params.append(int(question_id))
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM question_receipt_events
            {where_sql}
            ORDER BY event_id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["detail"] = json.loads(str(d.get("detail_json") or "{}"))
        except (json.JSONDecodeError, TypeError):
            d["detail"] = {}
        d["created_at_local"] = to_local(d.get("created_at"))
        out.append(d)
    return out


def get_approved_style_candidates(
    subject: str,
    *,
    limit: int = 40,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return approved bank/published questions for a subject to select few-shot style examples."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT qs.question_id, qs.question_text, qs.option_a, qs.option_b, qs.option_c, qs.option_d,
                   qs.correct_option, qs.explanation, q.subject, q.topic, q.difficulty,
                   COALESCE(qi.concept, q.topic) AS concept,
                   COALESCE(qi.bloom_level, 'Understand') AS bloom_level
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE LOWER(q.subject) = LOWER(?)
              AND COALESCE(qi.review_status, 'approved') = 'approved'
              AND COALESCE(qw.status, 'published') IN ('published', 'bank')
            ORDER BY CASE WHEN COALESCE(qw.status, 'published') = 'bank' THEN 0 ELSE 1 END, qs.question_id DESC
            LIMIT ?
            """,
            (subject.strip(), max(1, min(int(limit), 100))),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Feature 3 — Hint Ladder Quiz Settings & Aggregate Diagnostics Analytics
# ---------------------------------------------------------------------------


def get_quiz_settings(
    quiz_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return Faculty Hint Ladder configuration (`hints_enabled`, `credit_preset`) for a quiz."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT quiz_id, hints_enabled, credit_preset FROM quiz_settings WHERE quiz_id = ?",
            (int(quiz_id),),
        ).fetchone()
    if row is None:
        return {"quiz_id": int(quiz_id), "hints_enabled": True, "credit_preset": "standard"}
    preset = str(row["credit_preset"] or "standard")
    if preset not in scoring.HINT_CREDIT_PRESETS:
        preset = "standard"
    return {
        "quiz_id": int(row["quiz_id"]),
        "hints_enabled": bool(row["hints_enabled"]),
        "credit_preset": preset,
    }


def save_quiz_settings(
    quiz_id: int,
    *,
    hints_enabled: bool,
    credit_preset: str = "standard",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create or update Faculty Hint Ladder policy for a quiz without mutating `quizzes`."""
    clean_preset = str(credit_preset or "standard").strip().lower()
    if clean_preset not in scoring.HINT_CREDIT_PRESETS:
        raise ValueError(
            f"Unsupported credit_preset '{credit_preset}'. Choose one of {list(scoring.HINT_CREDIT_PRESETS)}."
        )
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        exists = conn.execute("SELECT 1 FROM quizzes WHERE quiz_id = ?", (int(quiz_id),)).fetchone()
        if exists is None:
            raise ValueError(f"Unknown quiz_id: {quiz_id}.")
        conn.execute(
            """
            INSERT INTO quiz_settings (quiz_id, hints_enabled, credit_preset, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(quiz_id) DO UPDATE SET
                hints_enabled = excluded.hints_enabled,
                credit_preset = excluded.credit_preset,
                updated_at = CURRENT_TIMESTAMP
            """,
            (int(quiz_id), 1 if hints_enabled else 0, clean_preset),
        )
    return {
        "quiz_id": int(quiz_id),
        "hints_enabled": bool(hints_enabled),
        "credit_preset": clean_preset,
    }


def get_faculty_hint_analytics(
    *,
    subject: str | None = None,
    quiz_id: int | None = None,
    difficulty: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return cohort-aggregate Hint Ladder usage metrics (strictly aggregate; no student PII)."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject)
    if quiz_id is not None:
        clauses.append("q.quiz_id = ?")
        params.append(int(quiz_id))
    if difficulty and difficulty in ("Easy", "Medium"):
        clauses.append("q.difficulty = ?")
        params.append(difficulty)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                aqd.hint_level,
                aqd.awarded_credit,
                aqd.time_seconds,
                aa.is_correct
            FROM attempt_question_diagnostics AS aqd
            INNER JOIN attempts AS a ON a.attempt_id = aqd.attempt_id
            INNER JOIN attempt_answers AS aa
                ON aa.attempt_id = aqd.attempt_id AND aa.question_id = aqd.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            {where_sql}
            """,
            tuple(params),
        ).fetchall()

    rungs = {0: 0, 1: 0, 2: 0, 3: 0}
    total_diag = len(rows)
    no_hint_correct = 0
    no_hint_total = 0
    hinted_correct = 0
    hinted_total = 0
    total_credit = 0.0
    total_time = 0.0
    by_quiz: dict[int, dict[str, Any]] = {}

    for r in rows:
        lvl = max(0, min(3, int(r["hint_level"] or 0)))
        rungs[lvl] += 1
        correct_flag = bool(r["is_correct"])
        credit = float(r["awarded_credit"] or 0.0)
        t_s = float(r["time_seconds"] or 0.0)
        total_credit += credit
        total_time += t_s
        if lvl == 0:
            no_hint_total += 1
            if correct_flag:
                no_hint_correct += 1
        else:
            hinted_total += 1
            if correct_flag:
                hinted_correct += 1

        qid_val = int(r["quiz_id"])
        q_bucket = by_quiz.setdefault(
            qid_val,
            {
                "quiz_code": format_quiz_code(qid_val),
                "subject": str(r["subject"]),
                "topic": str(r["topic"]),
                "responses": 0,
                "rung_1": 0,
                "rung_2": 0,
                "rung_3": 0,
                "avg_credit_sum": 0.0,
            },
        )
        q_bucket["responses"] += 1
        q_bucket["avg_credit_sum"] += credit
        if lvl == 1:
            q_bucket["rung_1"] += 1
        elif lvl == 2:
            q_bucket["rung_2"] += 1
        elif lvl == 3:
            q_bucket["rung_3"] += 1

    quiz_rows = [
        {
            "quiz_code": b["quiz_code"],
            "subject": b["subject"],
            "topic": b["topic"],
            "responses": b["responses"],
            "hints_used": b["rung_1"] + b["rung_2"] + b["rung_3"],
            "rung_1": b["rung_1"],
            "rung_2": b["rung_2"],
            "rung_3": b["rung_3"],
            "avg_credit_pct": round((b["avg_credit_sum"] / b["responses"]) * 100.0, 1) if b["responses"] else 0.0,
        }
        for b in sorted(by_quiz.values(), key=lambda x: x["quiz_code"], reverse=True)
    ]

    return {
        "total_responses": total_diag,
        "hints_opened_responses": hinted_total,
        "hint_rate_pct": round((hinted_total / total_diag) * 100.0, 1) if total_diag else 0.0,
        "rungs": rungs,
        "unassisted_accuracy_pct": round((no_hint_correct / no_hint_total) * 100.0, 1) if no_hint_total else 0.0,
        "assisted_accuracy_pct": round((hinted_correct / hinted_total) * 100.0, 1) if hinted_total else 0.0,
        "avg_awarded_credit_pct": round((total_credit / total_diag) * 100.0, 1) if total_diag else 0.0,
        "avg_time_seconds": round(total_time / total_diag, 1) if total_diag else 0.0,
        "by_quiz": quiz_rows,
    }


# ---------------------------------------------------------------------------
# Feature 4 — Misconception DNA Persistence, Radar & Student Study Snapshots
# ---------------------------------------------------------------------------


def _upsert_question_misconceptions_conn(
    conn: sqlite3.Connection,
    question_id: int,
    correct_option: str,
    items: Any,
) -> list[dict[str, Any]]:
    """Validate and upsert per-option distractor misconceptions inside an open transaction."""
    if not items:
        return []
    validated_payload = QuestionMisconceptionsPayload.model_validate(
        {
            "question_id": int(question_id),
            "correct_option": str(correct_option).strip().upper(),
            "items": list(items),
        }
    )
    valid_cids = {
        int(r["chunk_id"])
        for r in conn.execute("SELECT chunk_id FROM source_chunks").fetchall()
    }
    saved: list[dict[str, Any]] = []
    for item in validated_payload.items:
        safe_cid = (
            int(item.supporting_chunk_id)
            if (item.supporting_chunk_id is not None and int(item.supporting_chunk_id) in valid_cids)
            else None
        )
        is_unclassified = item.misconception_label == "unclassified"
        verified_int = 0 if is_unclassified else (1 if item.verified else 0)
        src_val = "unclassified" if is_unclassified else item.source
        conn.execute(
            """
            INSERT INTO question_misconceptions (
                question_id, option_key, misconception_label, description,
                corrective_explanation, supporting_chunk_id, evidence_quote,
                verified, source, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(question_id, option_key) DO UPDATE SET
                misconception_label = excluded.misconception_label,
                description = excluded.description,
                corrective_explanation = excluded.corrective_explanation,
                supporting_chunk_id = excluded.supporting_chunk_id,
                evidence_quote = excluded.evidence_quote,
                verified = excluded.verified,
                source = excluded.source,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                int(question_id),
                item.option_key,
                item.misconception_label,
                item.description,
                item.corrective_explanation,
                safe_cid,
                item.evidence_quote,
                verified_int,
                src_val,
            ),
        )
        saved.append(
            {
                "question_id": int(question_id),
                "option_key": item.option_key,
                "misconception_label": item.misconception_label,
                "description": item.description,
                "corrective_explanation": item.corrective_explanation,
                "supporting_chunk_id": safe_cid,
                "evidence_quote": item.evidence_quote,
                "verified": bool(verified_int),
                "source": src_val,
            }
        )
    return saved


def save_question_misconceptions(
    question_id: int,
    items: Any,
    *,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Validate and persist distractor misconception metadata for one question."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        qrow = conn.execute(
            "SELECT correct_option FROM questions WHERE question_id = ?",
            (int(question_id),),
        ).fetchone()
        if qrow is None:
            raise ValueError(f"Unknown question_id: {question_id}.")
        return _upsert_question_misconceptions_conn(
            conn,
            int(question_id),
            str(qrow["correct_option"]),
            items,
        )


def get_question_misconceptions(
    question_id: int,
    *,
    verified_only: bool = False,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return distractor misconception rows for a single question ordered A..D."""
    init_course_brain_db(db_path)
    clause = "WHERE qm.question_id = ?"
    if verified_only:
        clause += " AND qm.verified = 1 AND qm.misconception_label != 'unclassified'"
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT qm.*,
                   sc.source_locator AS chunk_locator,
                   sc.content AS chunk_content,
                   sd.original_filename AS source_filename
            FROM question_misconceptions AS qm
            LEFT JOIN source_chunks AS sc ON sc.chunk_id = qm.supporting_chunk_id
            LEFT JOIN source_documents AS sd ON sd.document_id = sc.document_id
            {clause}
            ORDER BY qm.option_key ASC
            """,
            (int(question_id),),
        ).fetchall()
    return [{**dict(r), "verified": bool(r["verified"])} for r in rows]


def get_misconceptions_for_questions(
    question_ids: list[int] | tuple[int, ...],
    *,
    db_path: str | Path | None = None,
) -> dict[int, dict[str, dict[str, Any]]]:
    """Return nested `{question_id: {option_key: misconception_dict}}` map."""
    if not question_ids:
        return {}
    init_course_brain_db(db_path)
    clean_ids = [int(x) for x in question_ids]
    ph = ",".join("?" for _ in clean_ids)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT qm.*,
                   sc.source_locator AS chunk_locator,
                   sd.original_filename AS source_filename
            FROM question_misconceptions AS qm
            LEFT JOIN source_chunks AS sc ON sc.chunk_id = qm.supporting_chunk_id
            LEFT JOIN source_documents AS sd ON sd.document_id = sc.document_id
            WHERE qm.question_id IN ({ph})
            ORDER BY qm.option_key ASC
            """,
            tuple(clean_ids),
        ).fetchall()
    grouped: dict[int, dict[str, dict[str, Any]]] = {}
    for r in rows:
        d = {**dict(r), "verified": bool(r["verified"])}
        grouped.setdefault(int(r["question_id"]), {})[str(r["option_key"]).upper()] = d
    return grouped


def get_student_timed_history(
    student_name: str,
    *,
    db_path: str | Path | None = None,
) -> tuple[float | None, int]:
    """Return `(median_seconds, timed_response_count)` strictly for one student."""
    init_course_brain_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return None, 0
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT aqd.time_seconds
            FROM attempt_question_diagnostics AS aqd
            INNER JOIN attempts AS a ON a.attempt_id = aqd.attempt_id
            WHERE LOWER(a.student_name) = LOWER(?)
              AND aqd.time_seconds > 0.0
            """,
            (cleaned,),
        ).fetchall()
    vals = [float(r["time_seconds"]) for r in rows]
    if not vals:
        return None, 0
    return float(statistics.median(vals)), len(vals)


def get_misconception_radar_data(
    *,
    subject: str | None = None,
    topic: str | None = None,
    concept: str | None = None,
    origin_filter: str = "all",
    min_sample: int | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return aggregate cohort Misconception Radar analytics (ZERO student PII rows).

    Enforces `min_sample` before presenting percentages as reliable cohort signals,
    tracks seeded vs live attempt counts, confidence breakdowns, affected questions,
    linked corrective Course Brain passages, and recent-vs-earlier trend deltas.
    """
    init_course_brain_db(db_path)
    threshold = max(2, int(min_sample if min_sample is not None else config.get_radar_min_sample()))

    clauses: list[str] = []
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject)
    if topic and topic != "All topics":
        clauses.append("q.topic = ?")
        params.append(topic)
    if concept and concept != "All concepts":
        clauses.append("COALESCE(qi.concept, q.topic) = ?")
        params.append(concept)
    if origin_filter in ("seeded_demo", "live_demo"):
        clauses.append("COALESCE(ao.origin, 'live_demo') = ?")
        params.append(origin_filter)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn(db_path) as conn:
        attempt_rows = conn.execute(
            f"""
            SELECT DISTINCT
                a.attempt_id,
                a.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                a.percentage,
                a.attempted_at,
                COALESCE(ao.origin, 'live_demo') AS attempt_origin
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            LEFT JOIN attempt_origin AS ao ON ao.attempt_id = a.attempt_id
            LEFT JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            {where_sql}
            ORDER BY a.attempt_id ASC
            """,
            tuple(params),
        ).fetchall()

        attempt_ids = [int(r["attempt_id"]) for r in attempt_rows]
        seeded_count = sum(1 for r in attempt_rows if str(r["attempt_origin"]) == "seeded_demo")
        live_count = len(attempt_rows) - seeded_count
        cohort_attempts = len(attempt_rows)
        meets_threshold = cohort_attempts >= threshold

        # Compute earliest vs recent half attempt ID split for trend analysis
        split_idx = max(1, cohort_attempts // 2) if cohort_attempts >= 2 else 1
        early_attempt_ids = set(attempt_ids[:split_idx]) if cohort_attempts >= 2 else set()
        recent_attempt_ids = set(attempt_ids[split_idx:]) if cohort_attempts >= 2 else set()

        ans_clauses = list(clauses)
        ans_params = list(params)
        ans_where = f"WHERE {' AND '.join(ans_clauses)}" if ans_clauses else ""

        detail_rows = conn.execute(
            f"""
            SELECT
                aa.attempt_id,
                aa.question_id,
                aa.selected_option,
                aa.is_correct,
                q.quiz_id,
                q.subject,
                q.topic,
                q.difficulty,
                qs.question_text,
                qs.option_a,
                qs.option_b,
                qs.option_c,
                qs.option_d,
                qs.correct_option,
                COALESCE(qi.concept, q.topic) AS concept,
                COALESCE(qi.review_status, 'approved') AS review_status,
                COALESCE(aqd.confidence, 'unset') AS confidence,
                aqd.error_class,
                qm.misconception_id,
                COALESCE(qm.misconception_label, 'unclassified') AS misconception_label,
                COALESCE(qm.verified, 0) AS misc_verified,
                COALESCE(qm.description, '') AS misc_description,
                COALESCE(qm.corrective_explanation, '') AS misc_correction,
                COALESCE(qm.supporting_chunk_id, qe.chunk_id) AS linked_chunk_id,
                COALESCE(NULLIF(qm.evidence_quote, ''), COALESCE(qe.evidence_quote, '')) AS linked_quote,
                COALESCE(sc_m.source_locator, COALESCE(qe.source_locator, '')) AS linked_locator,
                COALESCE(sd_m.original_filename, COALESCE(sd_e.original_filename, '')) AS linked_file
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN questions AS qs ON qs.question_id = aa.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            LEFT JOIN attempt_origin AS ao ON ao.attempt_id = a.attempt_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            LEFT JOIN attempt_question_diagnostics AS aqd
                ON aqd.attempt_id = aa.attempt_id AND aqd.question_id = aa.question_id
            LEFT JOIN question_misconceptions AS qm
                ON qm.question_id = aa.question_id AND qm.option_key = aa.selected_option
            LEFT JOIN source_chunks AS sc_m ON sc_m.chunk_id = qm.supporting_chunk_id
            LEFT JOIN source_documents AS sd_m ON sd_m.document_id = sc_m.document_id
            LEFT JOIN question_evidence AS qe ON qe.question_id = qs.question_id
            LEFT JOIN source_chunks AS sc_e ON sc_e.chunk_id = qe.chunk_id
            LEFT JOIN source_documents AS sd_e ON sd_e.document_id = sc_e.document_id
            {ans_where}
            ORDER BY aa.attempt_id DESC, aa.question_id ASC
            """,
            tuple(ans_params),
        ).fetchall()

        pending_review_cnt = int(
            conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM question_intelligence AS qi
                INNER JOIN questions AS qs ON qs.question_id = qi.question_id
                INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
                WHERE qi.review_status IN ('needs_review', 'draft')
                  AND (? IS NULL OR ? = 'All subjects' OR q.subject = ?)
                """,
                (subject, subject, subject),
            ).fetchone()["cnt"]
        )

    label_buckets: dict[str, dict[str, Any]] = {}
    wrong_items_total = 0
    verified_misc_hits = 0
    error_class_counts: dict[str, int] = {
        "likely_misconception": 0,
        "knowledge_gap": 0,
        "careless_slip": 0,
        "possible_lucky_guess": 0,
        "understood": 0,
        "unclassified": 0,
    }
    question_hotspots: dict[int, dict[str, Any]] = {}
    seen_attempt_label: set[tuple[int, str]] = set()
    seen_early_attempt_label: dict[str, set[int]] = {}
    seen_recent_attempt_label: dict[str, set[int]] = {}
    seen_pair_keys: set[tuple[int, int]] = set()

    for r in detail_rows:
        aid = int(r["attempt_id"])
        qid = int(r["question_id"])
        # Prevent duplicate joins when a question has multiple question_evidence rows
        if (aid, qid) in seen_pair_keys:
            continue
        seen_pair_keys.add((aid, qid))

        err_cls = str(r["error_class"] or "unclassified")
        if err_cls not in error_class_counts:
            err_cls = "unclassified"
        error_class_counts[err_cls] += 1

        sel = r["selected_option"]
        is_corr = bool(r["is_correct"])
        if is_corr or sel is None:
            continue

        wrong_items_total += 1
        conf_key = str(r["confidence"] or "unset").lower()
        if conf_key not in ("guess", "sure", "certain", "unset"):
            conf_key = "unset"

        q_bucket = question_hotspots.setdefault(
            qid,
            {
                "question_id": qid,
                "quiz_code": format_quiz_code(int(r["quiz_id"])),
                "subject": str(r["subject"]),
                "topic": str(r["topic"]),
                "concept": str(r["concept"]),
                "question_text": str(r["question_text"]),
                "correct_option": str(r["correct_option"]),
                "wrong_count": 0,
                "high_conf_wrong": 0,
                "distractors": {},
            },
        )
        q_bucket["wrong_count"] += 1
        if conf_key in ("sure", "certain"):
            q_bucket["high_conf_wrong"] += 1
        q_bucket["distractors"][str(sel)] = q_bucket["distractors"].get(str(sel), 0) + 1

        is_verified = bool(int(r["misc_verified"] or 0))
        label = str(r["misconception_label"] or "unclassified").strip().lower()
        if not is_verified or label == "unclassified":
            continue

        verified_misc_hits += 1
        bucket = label_buckets.setdefault(
            label,
            {
                "misconception_label": label,
                "selection_count": 0,
                "attempt_ids": set(),
                "confidence": {"guess": 0, "sure": 0, "certain": 0, "unset": 0},
                "subjects": set(),
                "topics": set(),
                "concepts": set(),
                "affected_questions": {},
                "sample_description": str(r["misc_description"] or ""),
                "sample_correction": str(r["misc_correction"] or ""),
                "linked_passage": None,
            },
        )
        bucket["selection_count"] += 1
        bucket["attempt_ids"].add(aid)
        bucket["confidence"][conf_key] += 1
        bucket["subjects"].add(str(r["subject"]))
        bucket["topics"].add(str(r["topic"]))
        bucket["concepts"].add(str(r["concept"]))

        if (aid, label) not in seen_attempt_label:
            seen_attempt_label.add((aid, label))
            if aid in early_attempt_ids:
                seen_early_attempt_label.setdefault(label, set()).add(aid)
            if aid in recent_attempt_ids:
                seen_recent_attempt_label.setdefault(label, set()).add(aid)

        if bucket["linked_passage"] is None and r["linked_chunk_id"] is not None:
            bucket["linked_passage"] = {
                "chunk_id": int(r["linked_chunk_id"]),
                "original_filename": str(r["linked_file"] or "Course Notes"),
                "source_locator": str(r["linked_locator"] or ""),
                "quote": str(r["linked_quote"] or ""),
            }

        aq = bucket["affected_questions"].setdefault(
            qid,
            {
                "question_id": qid,
                "quiz_code": format_quiz_code(int(r["quiz_id"])),
                "subject": str(r["subject"]),
                "topic": str(r["topic"]),
                "question_text": str(r["question_text"]),
                "option_key": str(sel),
                "option_text": str(r[f"option_{str(sel).lower()}"]),
                "hits": 0,
            },
        )
        aq["hits"] += 1

    patterns: list[dict[str, Any]] = []
    for label, b in label_buckets.items():
        att_cnt = len(b["attempt_ids"])
        early_cnt = len(seen_early_attempt_label.get(label, set()))
        recent_cnt = len(seen_recent_attempt_label.get(label, set()))
        early_rate = round((early_cnt / len(early_attempt_ids)) * 100.0, 1) if early_attempt_ids else 0.0
        recent_rate = round((recent_cnt / len(recent_attempt_ids)) * 100.0, 1) if recent_attempt_ids else 0.0
        trend_delta = round(recent_rate - early_rate, 1) if (cohort_attempts >= threshold and early_attempt_ids and recent_attempt_ids) else None

        affected_list = sorted(b["affected_questions"].values(), key=lambda x: (-x["hits"], x["question_id"]))
        patterns.append(
            {
                "misconception_label": label,
                "selection_count": int(b["selection_count"]),
                "attempts_affected": att_cnt,
                "attempts_affected_pct": round((att_cnt / cohort_attempts) * 100.0, 1) if (meets_threshold and cohort_attempts) else None,
                "early_rate_pct": early_rate if meets_threshold else None,
                "recent_rate_pct": recent_rate if meets_threshold else None,
                "trend_delta_pct": trend_delta,
                "confidence": b["confidence"],
                "subjects": sorted(b["subjects"]),
                "topics": sorted(b["topics"]),
                "concepts": sorted(b["concepts"]),
                "sample_description": b["sample_description"],
                "sample_correction": b["sample_correction"],
                "linked_passage": b["linked_passage"],
                "affected_questions": affected_list,
                "recommended_reteach_topic": (
                    f"{sorted(b['subjects'])[0]} — {sorted(b['topics'])[0]} ({label})"
                    if b["subjects"] and b["topics"]
                    else label
                ),
            }
        )

    patterns.sort(key=lambda p: (-p["attempts_affected"], -p["selection_count"], p["misconception_label"]))
    high_error_questions = sorted(
        question_hotspots.values(),
        key=lambda q: (-q["wrong_count"], -q["high_conf_wrong"], q["question_id"]),
    )

    recommended_reteach_topics: list[dict[str, Any]] = []
    seen_rt: set[tuple[str, str]] = set()
    for pat in patterns:
        for t_item in pat["affected_questions"]:
            key_st = (t_item["subject"], t_item["topic"])
            if key_st in seen_rt:
                continue
            seen_rt.add(key_st)
            recommended_reteach_topics.append(
                {
                    "subject": t_item["subject"],
                    "topic": t_item["topic"],
                    "dominant_misconception": pat["misconception_label"],
                    "attempts_affected": pat["attempts_affected"],
                }
            )
            if len(recommended_reteach_topics) >= 5:
                break

    return {
        "cohort_attempts": cohort_attempts,
        "seeded_attempts": seeded_count,
        "live_attempts": live_count,
        "min_sample_threshold": threshold,
        "meets_sample_threshold": meets_threshold,
        "wrong_responses_total": wrong_items_total,
        "verified_misconception_hits": verified_misc_hits,
        "pending_review_count": pending_review_cnt,
        "error_class_counts": error_class_counts,
        "misconception_patterns": patterns,
        "high_error_questions": high_error_questions[:10],
        "recommended_reteach_topics": recommended_reteach_topics,
    }


def get_student_study_snapshot(
    student_name: str,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return a strictly single-student study snapshot (zero cross-student exposure)."""
    init_course_brain_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return {
            "student_name": "",
            "attempt_count": 0,
            "answered_count": 0,
            "latest_attempt_at": "",
            "strengths": [],
            "concepts_to_revisit": [],
            "repeated_misconceptions": [],
            "reading_pointers": [],
            "practice_quizzes": [],
            "due_daily5": [],
            "signal_summary": {},
        }

    with get_conn(db_path) as conn:
        attempts_rows = conn.execute(
            """
            SELECT a.attempt_id, a.quiz_id, a.percentage, a.attempted_at, q.subject, q.topic, q.difficulty
            FROM attempts AS a
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            WHERE LOWER(a.student_name) = LOWER(?)
            ORDER BY a.attempt_id DESC
            """,
            (cleaned,),
        ).fetchall()

        ans_rows = conn.execute(
            """
            SELECT
                aa.attempt_id,
                aa.question_id,
                aa.selected_option,
                aa.is_correct,
                q.quiz_id,
                q.subject,
                q.topic,
                COALESCE(qi.concept, q.topic) AS concept,
                qs.question_text,
                qs.correct_option,
                aqd.confidence,
                aqd.error_class,
                qm.misconception_label,
                qm.verified AS misc_verified,
                qm.corrective_explanation,
                COALESCE(qm.supporting_chunk_id, qe.chunk_id) AS chunk_id,
                COALESCE(NULLIF(qm.evidence_quote, ''), COALESCE(qe.evidence_quote, '')) AS evidence_quote,
                COALESCE(sc_m.source_locator, COALESCE(qe.source_locator, '')) AS source_locator,
                COALESCE(sd_m.original_filename, COALESCE(sd_e.original_filename, '')) AS source_file
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN questions AS qs ON qs.question_id = aa.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            LEFT JOIN attempt_question_diagnostics AS aqd
                ON aqd.attempt_id = aa.attempt_id AND aqd.question_id = aa.question_id
            LEFT JOIN question_misconceptions AS qm
                ON qm.question_id = aa.question_id AND qm.option_key = aa.selected_option
            LEFT JOIN source_chunks AS sc_m ON sc_m.chunk_id = qm.supporting_chunk_id
            LEFT JOIN source_documents AS sd_m ON sd_m.document_id = sc_m.document_id
            LEFT JOIN question_evidence AS qe ON qe.question_id = qs.question_id
            LEFT JOIN source_chunks AS sc_e ON sc_e.chunk_id = qe.chunk_id
            LEFT JOIN source_documents AS sd_e ON sd_e.document_id = sc_e.document_id
            WHERE LOWER(a.student_name) = LOWER(?)
            ORDER BY aa.attempt_id DESC, aa.question_id ASC
            """,
            (cleaned,),
        ).fetchall()

        due_daily5: list[dict[str, Any]] = []
        if _table_exists(conn, "student_review_schedule"):
            try:
                due_rows = conn.execute(
                    """
                    SELECT srs.question_id, srs.next_due_at, qs.question_text, q.subject, q.topic, q.quiz_id
                    FROM student_review_schedule AS srs
                    INNER JOIN questions AS qs ON qs.question_id = srs.question_id
                    INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
                    WHERE LOWER(srs.student_name) = LOWER(?)
                      AND datetime(srs.next_due_at) <= datetime('now')
                    ORDER BY srs.next_due_at ASC
                    LIMIT 5
                    """,
                    (cleaned,),
                ).fetchall()
                due_daily5 = [dict(r) for r in due_rows]
            except sqlite3.Error:
                due_daily5 = []

        approved_quizzes = conn.execute(
            """
            SELECT q.quiz_id, q.subject, q.topic, q.difficulty, COUNT(qs.question_id) AS question_count
            FROM quizzes AS q
            INNER JOIN questions AS qs ON qs.quiz_id = q.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            WHERE COALESCE(qw.status, 'published') = 'published'
            GROUP BY q.quiz_id
            ORDER BY q.quiz_id DESC
            """
        ).fetchall()

    concept_stats: dict[tuple[str, str], dict[str, Any]] = {}
    misc_freq: dict[str, dict[str, Any]] = {}
    reading_map: dict[tuple[str, str], dict[str, Any]] = {}
    signal_summary: dict[str, int] = {}
    seen_pairs: set[tuple[int, int]] = set()
    answered_count = 0

    for r in ans_rows:
        key_aq = (int(r["attempt_id"]), int(r["question_id"]))
        if key_aq in seen_pairs:
            continue
        seen_pairs.add(key_aq)

        sig = str(r["error_class"] or "unclassified")
        signal_summary[sig] = signal_summary.get(sig, 0) + 1

        if r["selected_option"] is not None:
            answered_count += 1

        ckey = (str(r["subject"]), str(r["concept"]))
        cb = concept_stats.setdefault(
            ckey,
            {"subject": str(r["subject"]), "concept": str(r["concept"]), "total": 0, "correct": 0, "missed": 0},
        )
        cb["total"] += 1
        if bool(r["is_correct"]):
            cb["correct"] += 1
        else:
            cb["missed"] += 1
            if r["chunk_id"] is not None and r["evidence_quote"]:
                rp_key = (str(r["source_file"]), str(r["source_locator"]))
                reading_map.setdefault(
                    rp_key,
                    {
                        "subject": str(r["subject"]),
                        "concept": str(r["concept"]),
                        "chunk_id": int(r["chunk_id"]),
                        "original_filename": str(r["source_file"] or "Course Notes"),
                        "source_locator": str(r["source_locator"] or ""),
                        "quote": str(r["evidence_quote"] or "")[:240],
                    },
                )
            if r["selected_option"] is not None and bool(int(r["misc_verified"] or 0)):
                lbl = str(r["misconception_label"] or "unclassified").strip().lower()
                if lbl != "unclassified":
                    mb = misc_freq.setdefault(
                        lbl,
                        {
                            "misconception_label": lbl,
                            "occurrences": 0,
                            "subjects": set(),
                            "sample_correction": str(r["corrective_explanation"] or ""),
                        },
                    )
                    mb["occurrences"] += 1
                    mb["subjects"].add(str(r["subject"]))

    strengths: list[dict[str, Any]] = []
    concepts_to_revisit: list[dict[str, Any]] = []
    for cb in concept_stats.values():
        acc = round((cb["correct"] / cb["total"]) * 100.0, 1) if cb["total"] else 0.0
        entry = {**cb, "accuracy_pct": acc}
        if cb["missed"] > 0 or acc < 75.0:
            concepts_to_revisit.append(entry)
        if cb["correct"] > 0 and acc >= 75.0:
            strengths.append(entry)

    strengths.sort(key=lambda x: (-x["accuracy_pct"], -x["correct"]))
    concepts_to_revisit.sort(key=lambda x: (x["accuracy_pct"], -x["missed"]))

    weak_subjects = {c["subject"] for c in concepts_to_revisit}
    practice_quizzes = [
        {
            "quiz_id": int(qz["quiz_id"]),
            "quiz_code": format_quiz_code(int(qz["quiz_id"])),
            "subject": str(qz["subject"]),
            "topic": str(qz["topic"]),
            "difficulty": str(qz["difficulty"]),
            "question_count": int(qz["question_count"]),
        }
        for qz in approved_quizzes
        if (not weak_subjects or str(qz["subject"]) in weak_subjects)
    ][:4]

    repeated_misconceptions = [
        {
            "misconception_label": lbl,
            "occurrences": m["occurrences"],
            "subjects": sorted(m["subjects"]),
            "sample_correction": m["sample_correction"],
        }
        for lbl, m in sorted(misc_freq.items(), key=lambda kv: (-kv[1]["occurrences"], kv[0]))
    ]

    latest_ts = to_local(attempts_rows[0]["attempted_at"]) if attempts_rows else ""
    return {
        "student_name": cleaned,
        "attempt_count": len(attempts_rows),
        "answered_count": answered_count,
        "latest_attempt_at": latest_ts,
        "strengths": strengths[:6],
        "concepts_to_revisit": concepts_to_revisit[:6],
        "repeated_misconceptions": repeated_misconceptions[:6],
        "reading_pointers": list(reading_map.values())[:5],
        "practice_quizzes": practice_quizzes,
        "due_daily5": due_daily5,
        "signal_summary": signal_summary,
    }


def get_faculty_insight_snapshot(
    *,
    subject: str | None = None,
    origin_filter: str = "all",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Assemble grounded cohort data for the downloadable Faculty Insight Report."""
    radar = get_misconception_radar_data(
        subject=subject,
        origin_filter=origin_filter,
        db_path=db_path,
    )
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        pending_items = conn.execute(
            """
            SELECT qs.question_id, qs.question_text, q.quiz_id, q.subject, q.topic,
                   qi.review_status, qi.evidence_status
            FROM question_intelligence AS qi
            INNER JOIN questions AS qs ON qs.question_id = qi.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            WHERE qi.review_status IN ('needs_review', 'draft')
              AND (? IS NULL OR ? = 'All subjects' OR q.subject = ?)
            ORDER BY qs.question_id DESC
            LIMIT 15
            """,
            (subject, subject, subject),
        ).fetchall()

        concept_perf = conn.execute(
            """
            SELECT
                q.subject,
                COALESCE(qi.concept, q.topic) AS concept,
                COUNT(*) AS responses,
                SUM(aa.is_correct) AS correct_cnt,
                ROUND(100.0 * SUM(aa.is_correct) / COUNT(*), 1) AS accuracy_pct
            FROM attempt_answers AS aa
            INNER JOIN attempts AS a ON a.attempt_id = aa.attempt_id
            INNER JOIN questions AS qs ON qs.question_id = aa.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = a.quiz_id
            LEFT JOIN attempt_origin AS ao ON ao.attempt_id = a.attempt_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE (? IS NULL OR ? = 'All subjects' OR q.subject = ?)
              AND (? = 'all' OR COALESCE(ao.origin, 'live_demo') = ?)
            GROUP BY q.subject, COALESCE(qi.concept, q.topic)
            ORDER BY accuracy_pct ASC, responses DESC
            LIMIT 10
            """,
            (subject, subject, subject, origin_filter, origin_filter),
        ).fetchall()

    return {
        "subject_filter": subject or "All subjects",
        "origin_filter": origin_filter,
        "radar": radar,
        "hardest_concepts": [dict(r) for r in concept_perf],
        "items_needing_review": [dict(r) for r in pending_items],
    }


# ---------------------------------------------------------------------------
# Feature 5 — Adaptive Compass, Daily 5 Schedule & Self-Healing Bank CRUD
# ---------------------------------------------------------------------------


def get_student_mastery_map(
    student_name: str,
    *,
    subject: str | None = None,
    db_path: str | Path | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Return `{(subject, concept): row_dict}` strictly scoped to one student."""
    init_course_brain_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return {}
    clauses = ["LOWER(student_name) = LOWER(?)"]
    params: list[Any] = [cleaned]
    if subject and subject != "All subjects":
        clauses.append("subject = ?")
        params.append(subject)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM student_concept_mastery
            WHERE {' AND '.join(clauses)}
            ORDER BY ability_estimate ASC, updated_at DESC
            """,
            tuple(params),
        ).fetchall()
    return {(str(r["subject"]), str(r["concept"])): dict(r) for r in rows}


def get_student_mastery_list(
    student_name: str,
    *,
    subject: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return sorted concept mastery records strictly for one student."""
    return list(get_student_mastery_map(student_name, subject=subject, db_path=db_path).values())


def upsert_student_concept_mastery(
    *,
    student_name: str,
    subject: str,
    concept: str,
    ability_estimate: float,
    mastery_band: str,
    raw_correct_delta: int,
    raw_attempt_delta: int,
    hint_credit_delta: float,
    last_delta: float,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Atomically upsert bounded concept mastery estimate, keeping raw & hint-adjusted totals separate."""
    init_course_brain_db(db_path)
    cleaned_stud = " ".join(student_name.strip().split())
    cleaned_subj = " ".join(subject.strip().split())
    cleaned_con = " ".join(concept.strip().split()) or cleaned_subj
    clamped_theta = max(0.05, min(0.95, float(ability_estimate)))
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO student_concept_mastery (
                student_name, subject, concept, ability_estimate, mastery_band,
                raw_correct_count, raw_attempt_count, hint_adjusted_credit_sum,
                last_delta, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(student_name, subject, concept) DO UPDATE SET
                ability_estimate = excluded.ability_estimate,
                mastery_band = excluded.mastery_band,
                raw_correct_count = student_concept_mastery.raw_correct_count + excluded.raw_correct_count,
                raw_attempt_count = student_concept_mastery.raw_attempt_count + excluded.raw_attempt_count,
                hint_adjusted_credit_sum = ROUND(student_concept_mastery.hint_adjusted_credit_sum + excluded.hint_adjusted_credit_sum, 4),
                last_delta = excluded.last_delta,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                cleaned_stud,
                cleaned_subj,
                cleaned_con,
                round(clamped_theta, 4),
                mastery_band,
                max(0, int(raw_correct_delta)),
                max(0, int(raw_attempt_delta)),
                round(max(0.0, float(hint_credit_delta)), 4),
                round(float(last_delta), 4),
            ),
        )
        row = conn.execute(
            """
            SELECT * FROM student_concept_mastery
            WHERE student_name = ? AND subject = ? AND concept = ?
            """,
            (cleaned_stud, cleaned_subj, cleaned_con),
        ).fetchone()
    return dict(row) if row else {}


def schedule_review_item(
    *,
    student_name: str,
    question_id: int,
    subject: str,
    concept: str,
    due_offset_days: float = 0.0,
    interval_days: float = 1.0,
    status: str = "due",
    db_path: str | Path | None = None,
) -> int:
    """Insert or refresh a spaced-review schedule entry for one student and question."""
    init_course_brain_db(db_path)
    cleaned_stud = " ".join(student_name.strip().split())
    safe_status = status if status in ("pending", "due", "completed", "snoozed") else "due"
    safe_int = max(0.5, float(interval_days))
    offset_expr = f"{float(due_offset_days):+.2f} days"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO student_review_schedule (
                student_name, question_id, subject, concept, next_due_at,
                interval_days, repetition_count, status
            )
            VALUES (?, ?, ?, ?, datetime('now', ?), ?, 0, ?)
            ON CONFLICT(student_name, question_id) DO UPDATE SET
                subject = excluded.subject,
                concept = excluded.concept,
                next_due_at = excluded.next_due_at,
                interval_days = excluded.interval_days,
                status = excluded.status
            """,
            (
                cleaned_stud,
                int(question_id),
                subject.strip(),
                concept.strip() or subject.strip(),
                offset_expr,
                safe_int,
                safe_status,
            ),
        )
        row = conn.execute(
            "SELECT schedule_id FROM student_review_schedule WHERE student_name = ? AND question_id = ?",
            (cleaned_stud, int(question_id)),
        ).fetchone()
    return int(row["schedule_id"]) if row else 0


def get_due_daily5_items(
    student_name: str,
    *,
    limit: int = 5,
    include_upcoming: bool = False,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return genuinely due scheduled review items (max 5) strictly for one student."""
    init_course_brain_db(db_path)
    cleaned = " ".join(student_name.strip().split())
    if not cleaned:
        return []
    bounded = max(1, min(int(limit), 10))
    due_clause = (
        "srs.status IN ('due', 'pending')"
        if include_upcoming
        else "srs.status IN ('due', 'pending') AND datetime(srs.next_due_at) <= datetime('now')"
    )
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT srs.*, qs.question_text, qs.option_a, qs.option_b, qs.option_c, qs.option_d,
                   qs.correct_option, qs.explanation, q.quiz_id, q.topic, q.difficulty,
                   COALESCE(qw.status, 'published') AS workflow_status,
                   COALESCE(qi.review_status, 'approved') AS review_status,
                   COALESCE(qi.is_retired, 0) AS is_retired
            FROM student_review_schedule AS srs
            INNER JOIN questions AS qs ON qs.question_id = srs.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            WHERE LOWER(srs.student_name) = LOWER(?)
              AND {due_clause}
              AND COALESCE(qi.review_status, 'approved') = 'approved'
              AND COALESCE(qw.status, 'published') IN ('published', 'bank')
              AND COALESCE(qi.is_retired, 0) = 0
            ORDER BY datetime(srs.next_due_at) ASC, srs.schedule_id ASC
            LIMIT ?
            """,
            (cleaned, bounded),
        ).fetchall()
    return [{**dict(r), "next_due_at_local": to_local(r["next_due_at"])} for r in rows]


def update_review_schedule_after_answer(
    *,
    schedule_id: int,
    new_interval_days: float,
    new_rep_count: int,
    new_status: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Update spaced interval and next due date cleanly after a Daily 5 review response."""
    init_course_brain_db(db_path)
    safe_int = max(0.5, min(60.0, float(new_interval_days)))
    safe_status = new_status if new_status in ("pending", "due", "completed", "snoozed") else "pending"
    offset_expr = f"+{safe_int:.2f} days"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE student_review_schedule
            SET interval_days = ?,
                repetition_count = ?,
                last_reviewed_at = CURRENT_TIMESTAMP,
                next_due_at = datetime('now', ?),
                status = ?
            WHERE schedule_id = ?
            """,
            (safe_int, max(0, int(new_rep_count)), offset_expr, safe_status, int(schedule_id)),
        )
        row = conn.execute(
            "SELECT * FROM student_review_schedule WHERE schedule_id = ?",
            (int(schedule_id),),
        ).fetchone()
    return {**dict(row), "next_due_at_local": to_local(row["next_due_at"])} if row else {}


def create_adaptive_session(
    *,
    student_name: str,
    subject: str,
    concepts: list[str],
    target_length: int,
    hints_enabled: bool,
    db_path: str | Path | None = None,
) -> int:
    """Create a persistent Adaptive Practice session scoped to one student."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO adaptive_sessions (
                student_name, subject, concepts_json, target_length, hints_enabled, status
            ) VALUES (?, ?, ?, ?, ?, 'active')
            """,
            (
                " ".join(student_name.strip().split()),
                subject.strip(),
                json.dumps(list(concepts)),
                int(target_length),
                1 if hints_enabled else 0,
            ),
        )
        return int(cur.lastrowid)


def get_adaptive_session(
    session_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Load an adaptive session plus its ordered step items."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        srow = conn.execute(
            "SELECT * FROM adaptive_sessions WHERE session_id = ?",
            (int(session_id),),
        ).fetchone()
        if srow is None:
            return None
        items = conn.execute(
            """
            SELECT asi.*, qs.question_text, qs.option_a, qs.option_b, qs.option_c, qs.option_d,
                   qs.correct_option, qs.explanation, q.difficulty, q.topic
            FROM adaptive_session_items AS asi
            INNER JOIN questions AS qs ON qs.question_id = asi.question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            WHERE asi.session_id = ?
            ORDER BY asi.step_number ASC
            """,
            (int(session_id),),
        ).fetchall()
    session_d = dict(srow)
    try:
        session_d["concepts"] = json.loads(str(session_d.get("concepts_json") or "[]"))
    except (json.JSONDecodeError, TypeError):
        session_d["concepts"] = []
    session_d["hints_enabled"] = bool(session_d["hints_enabled"])
    session_d["items"] = [dict(r) for r in items]
    return session_d


def record_adaptive_step(
    *,
    session_id: int,
    step_number: int,
    question_id: int,
    concept: str,
    selection_reason: str,
    selected_option: str,
    is_correct: bool,
    confidence: str | None,
    hint_level: int,
    awarded_credit: float,
    time_seconds: float,
    theta_before: float,
    theta_after: float,
    db_path: str | Path | None = None,
) -> None:
    """Persist one adaptive question step and update session counters atomically."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO adaptive_session_items (
                session_id, step_number, question_id, concept, selection_reason,
                selected_option, is_correct, confidence, hint_level, awarded_credit,
                time_seconds, theta_before, theta_after, answered_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id, question_id) DO NOTHING
            """,
            (
                int(session_id),
                int(step_number),
                int(question_id),
                concept,
                selection_reason,
                selected_option,
                1 if is_correct else 0,
                confidence,
                int(hint_level),
                round(float(awarded_credit), 3),
                round(max(0.0, float(time_seconds)), 2),
                round(float(theta_before), 4),
                round(float(theta_after), 4),
            ),
        )
        conn.execute(
            """
            UPDATE adaptive_sessions
            SET answered_count = (SELECT COUNT(*) FROM adaptive_session_items WHERE session_id = ?),
                raw_correct_count = (SELECT COALESCE(SUM(is_correct), 0) FROM adaptive_session_items WHERE session_id = ?),
                hint_adjusted_sum = (SELECT ROUND(COALESCE(SUM(awarded_credit), 0.0), 3) FROM adaptive_session_items WHERE session_id = ?)
            WHERE session_id = ?
            """,
            (int(session_id), int(session_id), int(session_id), int(session_id)),
        )


def complete_adaptive_session(
    session_id: int,
    *,
    ended_early: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Finalize an adaptive session cleanly (`completed` or `ended_early`)."""
    init_course_brain_db(db_path)
    final_status = "ended_early" if ended_early else "completed"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE adaptive_sessions
            SET status = ?, completed_at = CURRENT_TIMESTAMP
            WHERE session_id = ?
            """,
            (final_status, int(session_id)),
        )
    return get_adaptive_session(session_id, db_path=db_path)


def upsert_question_item_stats(
    stats_rows: list[dict[str, Any]],
    *,
    db_path: str | Path | None = None,
) -> int:
    """Persist recalculated item analytics into `question_item_stats` while keeping resolution flags."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        for row in stats_rows:
            conn.execute(
                """
                INSERT INTO question_item_stats (
                    question_id, attempt_count, correct_count, empirical_difficulty,
                    distractor_counts_json, dead_distractors_json, discrimination_estimate,
                    suspected_miskey, difficulty_mismatch, health_flags_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(question_id) DO UPDATE SET
                    attempt_count = excluded.attempt_count,
                    correct_count = excluded.correct_count,
                    empirical_difficulty = excluded.empirical_difficulty,
                    distractor_counts_json = excluded.distractor_counts_json,
                    dead_distractors_json = excluded.dead_distractors_json,
                    discrimination_estimate = excluded.discrimination_estimate,
                    suspected_miskey = excluded.suspected_miskey,
                    difficulty_mismatch = excluded.difficulty_mismatch,
                    health_flags_json = excluded.health_flags_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    int(row["question_id"]),
                    int(row["attempt_count"]),
                    int(row["correct_count"]),
                    row.get("empirical_difficulty"),
                    json.dumps(row.get("distractor_counts") or {}),
                    json.dumps(row.get("dead_distractors") or []),
                    row.get("discrimination_estimate"),
                    1 if row.get("suspected_miskey") else 0,
                    1 if row.get("difficulty_mismatch") else 0,
                    json.dumps(row.get("health_flags") or []),
                ),
            )
    return len(stats_rows)


def set_item_health_resolution(
    question_id: int,
    resolution: str,
    note: str = "",
    *,
    db_path: str | Path | None = None,
) -> None:
    """Persist Faculty resolution (`open`, `snoozed`, `false_positive`, `revision_pending`, `resolved`)."""
    init_course_brain_db(db_path)
    valid = {"open", "snoozed", "false_positive", "revision_pending", "resolved"}
    safe_res = resolution if resolution in valid else "open"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO question_item_stats (question_id, faculty_resolution, resolution_note, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(question_id) DO UPDATE SET
                faculty_resolution = excluded.faculty_resolution,
                resolution_note = excluded.resolution_note,
                updated_at = CURRENT_TIMESTAMP
            """,
            (int(question_id), safe_res, str(note or "")[:300]),
        )


def retire_question_safely(
    question_id: int,
    *,
    retired: bool = True,
    db_path: str | Path | None = None,
) -> None:
    """Exclude an old question from future pickers WITHOUT mutating past quiz attempts."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        conn.execute(
            "UPDATE question_intelligence SET is_retired = ?, updated_at = CURRENT_TIMESTAMP WHERE question_id = ?",
            (1 if retired else 0, int(question_id)),
        )


def get_all_question_item_stats(
    *,
    subject: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Load persisted item health records joined with question & metadata fields."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("q.subject = ?")
        params.append(subject)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT qs.question_id, qs.quiz_id, qs.question_text, qs.option_a, qs.option_b, qs.option_c, qs.option_d,
                   qs.correct_option, qs.explanation, q.subject, q.topic, q.difficulty,
                   COALESCE(qw.status, 'published') AS workflow_status,
                   COALESCE(qi.concept, q.topic) AS concept,
                   COALESCE(qi.provenance, 'faculty') AS provenance,
                   COALESCE(qi.review_status, 'approved') AS review_status,
                   COALESCE(qi.evidence_status, 'evidence_missing') AS evidence_status,
                   qi.quality_score,
                   qi.audit_verdict,
                   qi.duplicate_flag,
                   qi.supersedes_question_id,
                   COALESCE(qi.is_retired, 0) AS is_retired,
                   COALESCE(qis.attempt_count, 0) AS attempt_count,
                   COALESCE(qis.correct_count, 0) AS correct_count,
                   qis.empirical_difficulty,
                   COALESCE(qis.distractor_counts_json, '{{}}') AS distractor_counts_json,
                   COALESCE(qis.dead_distractors_json, '[]') AS dead_distractors_json,
                   qis.discrimination_estimate,
                   COALESCE(qis.suspected_miskey, 0) AS suspected_miskey,
                   COALESCE(qis.difficulty_mismatch, 0) AS difficulty_mismatch,
                   COALESCE(qis.health_flags_json, '[]') AS health_flags_json,
                   COALESCE(qis.faculty_resolution, 'open') AS faculty_resolution,
                   COALESCE(qis.resolution_note, '') AS resolution_note
            FROM questions AS qs
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN quiz_workflow AS qw ON qw.quiz_id = q.quiz_id
            LEFT JOIN question_intelligence AS qi ON qi.question_id = qs.question_id
            LEFT JOIN question_item_stats AS qis ON qis.question_id = qs.question_id
            {where_sql}
            ORDER BY qs.question_id DESC
            """,
            tuple(params),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        for src_k, dst_k, default_v in (
            ("distractor_counts_json", "distractor_counts", {}),
            ("dead_distractors_json", "dead_distractors", []),
            ("health_flags_json", "health_flags", []),
        ):
            try:
                d[dst_k] = json.loads(str(d.get(src_k) or json.dumps(default_v)))
            except (json.JSONDecodeError, TypeError):
                d[dst_k] = default_v
        d["quiz_code"] = format_quiz_code(int(d["quiz_id"]))
        d["suspected_miskey"] = bool(d["suspected_miskey"])
        d["difficulty_mismatch"] = bool(d["difficulty_mismatch"])
        d["is_retired"] = bool(d["is_retired"])
        out.append(d)
    return out


def create_repair_proposal(
    *,
    source_question_id: int,
    proposed_question_text: str,
    proposed_option_a: str,
    proposed_option_b: str,
    proposed_option_c: str,
    proposed_option_d: str,
    proposed_correct_option: str,
    proposed_explanation: str,
    evidence_chunk_id: int | None = None,
    evidence_quote: str = "",
    audit_score: float | None = None,
    audit_verdict: str | None = None,
    findings: list[str] | None = None,
    trigger_flags: list[str] | None = None,
    repair_mode: str = "RULE-BASED",
    db_path: str | Path | None = None,
) -> int:
    """Create a pending Self-Healing Bank repair proposal without mutating existing questions."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        valid_cid = None
        if evidence_chunk_id is not None:
            chk = conn.execute(
                "SELECT chunk_id FROM source_chunks WHERE chunk_id = ?",
                (int(evidence_chunk_id),),
            ).fetchone()
            if chk is not None:
                valid_cid = int(chk["chunk_id"])
        cur = conn.execute(
            """
            INSERT INTO question_repair_proposals (
                source_question_id, proposed_question_text, proposed_option_a,
                proposed_option_b, proposed_option_c, proposed_option_d,
                proposed_correct_option, proposed_explanation, evidence_chunk_id,
                evidence_quote, audit_score, audit_verdict, findings_json,
                trigger_flags_json, repair_mode, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                int(source_question_id),
                proposed_question_text,
                proposed_option_a,
                proposed_option_b,
                proposed_option_c,
                proposed_option_d,
                str(proposed_correct_option).upper(),
                proposed_explanation,
                valid_cid,
                str(evidence_quote or "")[:360],
                audit_score,
                audit_verdict,
                json.dumps(list(findings or [])),
                json.dumps(list(trigger_flags or [])),
                str(repair_mode or "RULE-BASED"),
            ),
        )
        prop_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO question_item_stats (question_id, faculty_resolution, updated_at)
            VALUES (?, 'revision_pending', CURRENT_TIMESTAMP)
            ON CONFLICT(question_id) DO UPDATE SET
                faculty_resolution = 'revision_pending',
                updated_at = CURRENT_TIMESTAMP
            """,
            (int(source_question_id),),
        )
    return prop_id


def list_repair_proposals(
    *,
    status: str | None = None,
    source_question_id: int | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return Self-Healing Bank proposals joined with original question details."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if status and status != "All":
        clauses.append("p.status = ?")
        params.append(status)
    if source_question_id is not None:
        clauses.append("p.source_question_id = ?")
        params.append(int(source_question_id))
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT p.*,
                   qs.question_text AS orig_question_text,
                   qs.option_a AS orig_option_a,
                   qs.option_b AS orig_option_b,
                   qs.option_c AS orig_option_c,
                   qs.option_d AS orig_option_d,
                   qs.correct_option AS orig_correct_option,
                   qs.explanation AS orig_explanation,
                   q.subject, q.topic, q.difficulty,
                   sc.source_locator AS chunk_locator,
                   sd.original_filename AS source_filename
            FROM question_repair_proposals AS p
            INNER JOIN questions AS qs ON qs.question_id = p.source_question_id
            INNER JOIN quizzes AS q ON q.quiz_id = qs.quiz_id
            LEFT JOIN source_chunks AS sc ON sc.chunk_id = p.evidence_chunk_id
            LEFT JOIN source_documents AS sd ON sd.document_id = sc.document_id
            {where_sql}
            ORDER BY p.proposal_id DESC
            """,
            tuple(params),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        for sk, dk in (("findings_json", "findings"), ("trigger_flags_json", "trigger_flags")):
            try:
                d[dk] = json.loads(str(d.get(sk) or "[]"))
            except (json.JSONDecodeError, TypeError):
                d[dk] = []
        d["created_at_local"] = to_local(d.get("created_at"))
        out.append(d)
    return out


def update_repair_proposal_status(
    proposal_id: int,
    *,
    status: str,
    candidate_question_id: int | None = None,
    reviewer_note: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Update a Self-Healing Bank proposal status (`approved`, `rejected`, `snoozed`, `false_positive`)."""
    init_course_brain_db(db_path)
    valid = {"pending", "approved", "rejected", "snoozed", "false_positive"}
    safe_s = status if status in valid else "pending"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE question_repair_proposals
            SET status = ?,
                candidate_question_id = COALESCE(?, candidate_question_id),
                reviewer_note = ?,
                reviewed_at = CURRENT_TIMESTAMP
            WHERE proposal_id = ?
            """,
            (safe_s, candidate_question_id, str(reviewer_note or "")[:300], int(proposal_id)),
        )
        row = conn.execute(
            "SELECT * FROM question_repair_proposals WHERE proposal_id = ?",
            (int(proposal_id),),
        ).fetchone()
    return dict(row) if row else None


def record_galaxy_coverage_event(
    *,
    question_id: int,
    subject: str,
    concept: str,
    source_document_id: int | None = None,
    action: str = "approved_coverage",
    actor: str = "faculty",
    db_path: str | Path | None = None,
) -> int:
    """Log an explicit Knowledge Galaxy coverage change linked to an approved question."""
    init_course_brain_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO galaxy_coverage_events (question_id, subject, concept, source_document_id, action, actor)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (int(question_id), subject.strip(), concept.strip() or subject.strip(), source_document_id, action, actor),
        )
        return int(cur.lastrowid)


def get_galaxy_coverage_history(
    *,
    subject: str | None = None,
    limit: int = 40,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return ordered audit history showing which approved question & source covered each concept."""
    init_course_brain_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if subject and subject != "All subjects":
        clauses.append("gce.subject = ?")
        params.append(subject)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 200)))
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT gce.*, qs.question_text, sd.original_filename AS source_filename
            FROM galaxy_coverage_events AS gce
            INNER JOIN questions AS qs ON qs.question_id = gce.question_id
            LEFT JOIN source_documents AS sd ON sd.document_id = gce.source_document_id
            {where_sql}
            ORDER BY gce.event_id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [{**dict(r), "created_at_local": to_local(r["created_at"])} for r in rows]




