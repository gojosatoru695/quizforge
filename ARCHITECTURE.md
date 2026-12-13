# System Architecture & Engineering Design — QuizForge AI

## 1. System Overview

**QuizForge AI** is a closed-loop dual-portal university assessment platform separating Faculty authoring, RAG evidence curation, quality auditing, and cohort diagnostics from Student quiz-taking, progressive hint scaffolding, misconception review, adaptive mastery practice, and spaced review—all unified over one SQLite database (`quiz_app.db`). Built strictly on Python `3.10+`, Streamlit (`Obsidian Academic`), Pydantic v2, `python-dotenv`, SQLite FTS5, NumPy, Plotly, and the official `openai` SDK, it preserves every original 5-table schema contract while adding five connected learning capabilities (**Course Brain + Knowledge Galaxy**, **Receipts**, **Hint Ladder**, **Misconception DNA**, and **Adaptive Compass + Self-Healing Bank**).

---

## 2. Technology Stack & Environment

| Layer | Technology | Implemented Configuration |
| :--- | :--- | :--- |
| **Runtime** | Python `3.10+` | Verified on Python `3.12.10` inside `.venv` |
| **Web UI & Charts** | Streamlit (`>=1.50.0,<2.0.0`) + Plotly (`>=5.20.0`) | Installed `1.68.0` + Plotly `7.2.0`; Obsidian Academic theme + Google Fonts in `.streamlit/config.toml` |
| **Validation** | Pydantic v2 (`>=2.7.0,<3.0.0`) | Installed `2.14.4`; strict models in `schemas.py` (`QuizRequest`, `QuizPayload`, `MCQItem`, `BankImportRow`, `GroundedStudioDraftPayload`, `AuditReport`, `HintResult`, `MistakeAutopsyExplanation`, `AdaptiveSessionRequest`) |
| **AI & Embeddings** | `openai` SDK (`>=1.45.0`) + `python-dotenv` + `numpy` | OpenAI-compatible `LLM_*` endpoints (`OpenAI`, `Gemini`, `Groq`, `OpenRouter`, `NVIDIA NIM`) + isolated `EMBEDDING_*` & `AUDITOR_*` configs + offline `hashed_tfidf` fallback |
| **Course Ingestion** | `pymupdf`, `python-docx`, `python-pptx`, `openpyxl`, stdlib (`csv`, `json`) | Page/slide/sheet-aware extraction with SHA-256 deduplication and upload size caps (no OCR) |
| **Database & Search** | SQLite 3 (`sqlite3` + `FTS5`) | `quiz_app.db` (overridable via `QUIZ_DB_PATH`), `PRAGMA foreign_keys = ON`, 5 core tables + 19 supplementary tables + `source_chunks_fts` |
| **Testing** | `pytest` (`>=8.0.0`) + Streamlit `AppTest` | `157` automated tests across `18` modular test files (`QUIZ_DB_PATH` isolated) |

---

## 3. Modular Repository Architecture

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic palette, sidebar surface & Google Fonts
├── .env.example                  # Secret-free provider, auditor, embedding & threshold template
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, .pytest_cache/, *.db
├── requirements.txt              # Streamlit, Pydantic v2, OpenAI, NumPy, PyMuPDF, docx/pptx/openpyxl, Plotly, pytest
├── app.py                        # Entry router: page config, core + Course Brain init, CSS, Role Gate routing
├── config.py                     # Root .env loader, QUIZ_DB_PATH, separated LLM/Embedding/Auditor configs, secret redaction
├── schemas.py                    # Pydantic v2 validation contracts + human-readable friendly_errors()
├── llm_prompts.py                # Delimited lecturer SYSTEM_PROMPT, build_user_prompt(), build_repair_prompt()
├── llm_service.py                # OpenAI-compat client, extract_json(), 1-shot repair, test_llm_connection(), Mock routing
├── mock_bank.py                  # Subject alias/difflib lookup, tag ranking, seeded option shuffle, fallback templates
├── scoring.py                    # Deterministic evaluation, Raw vs Hint-Adjusted credit presets, cautious answer signals, MD/CSV exports
├── db.py                         # Unchanged 5-table core schema + 19 supplementary tables, FTS5, ON DELETE RESTRICT, immutable cloning
├── seed_db.py                    # Idempotent 30-student demo cohort seeder (10 quizzes, 60 Qs, 180 misconceptions, 35 attempts)
├── styles.py                     # DOM-verified additive CSS + HTML-escaped UI, option, highlight, hint & SVG score components
├── data/mock_bank/               # 5 JSON banks (12 Easy + 12 Medium per subject = 120 curated MCQs)
├── services/                     # Closed-loop business logic layer (isolated from UI views):
│   ├── __init__.py
│   ├── document_ingestion.py     # SHA-256 dedupe, safe parsing (PDF/DOCX/PPTX/XLSX/TXT/MD/CSV/JSON), archive/citation checks
│   ├── chunking.py               # Page- & heading-aware overlapping splitter + FTS5 synchronization
│   ├── embedding_service.py      # Separate EmbeddingProvider interface (dense OpenAI-compat vs deterministic hashed TF-IDF)
│   ├── vector_store.py           # SQLite float32 BLOB storage & strict (provider, model, dimensions, kind) isolation
│   ├── retrieval_service.py      # Hybrid SQLite FTS5 BM25 + Cosine RRF fusion with lexical SQL fallback
│   ├── question_bank_import.py   # Row-level CSV/XLSX/JSON bank importer, dupe detection & optional LLM PDF extraction
│   ├── knowledge_galaxy.py       # PCA 2D projection, coverage heatmap, duplicate clusters & Fill-This-Gap orchestrator
│   ├── evidence_service.py       # Normalized exact-substring verification, highlight spans & non-dup few-shot style selection
│   ├── question_auditor.py       # 10-dimension weighted quality auditor (AI_AUDITED vs RULE-BASED + deterministic blockers)
│   ├── grounded_generator.py     # Untrusted <evidence_chunk> generator + strict 1-rewrite repair loop
│   ├── hint_service.py           # 3-rung Hint Ladder, [_____] masking, anti-leak replacement & Focus Mode SessionTimer
│   ├── misconception_service.py  # Distractor verifier, Explain-my-mistake RAG (0 PII), Reteach drafts & Cohort/Study MD reports
│   ├── adaptive_service.py       # Bounded Elo/Rasch-inspired heuristic, ~70% challenge selector, Mastery Paths & Daily 5
│   └── item_health_service.py    # Threshold-gated item stats, cautious mis-key traps & non-destructive clone repair queue
├── views/                        # Pure presentation layer:
│   ├── role_gate.py              # Welcome & Faculty/Student Portal selection gate
│   ├── faculty_portal.py         # Faculty 9-destination sidebar, Dr. Ananya Rao demo profile, Engine controls
│   ├── faculty_builder.py        # AI Quiz Generator, Course-Grounded (Receipts) & Manual Quiz Builder
│   ├── receipts.py               # Receipts & Approval queue (verbatim highlight, 10-dim audit, misconception editor, publish gate)
│   ├── course_brain.py           # Course Materials, Question Bank Import, Knowledge Galaxy & Retrieval Inspector
│   ├── faculty_catalog.py        # Overview, Question Bank (+ Bank Health), My Quizzes & Assignments
│   ├── bank_health.py            # Self-Healing Bank comparison drawer & immutable versioned approval actions
│   ├── history.py                # Cohort Results & Analytics (filters, breakdowns, hotspots, exports)
│   ├── radar.py                  # Faculty Misconception Radar, sample-threshold gate, Create Reteach Quiz & Insight export
│   ├── lab.py                    # Database & Validation Lab (5 core + 19 extended tables, ER DOT, fault & parser lab)
│   ├── student_portal.py         # Student 8-destination sidebar, Home/Discover/Adaptive/Daily 5/Assessments/Results/History/Progress
│   ├── arena.py                  # Student quiz runner (Focus/Exam, Hints, Confidence, Focus Timer) & Mistake Autopsy + Explain RAG
│   ├── adaptive_arena.py         # Explicit Adaptive Practice stepper (Compass HUD) & Daily 5 due queue
│   └── studio.py                 # Legacy compatibility alias delegating cleanly to faculty_builder.render
├── tests/                        # 18 pytest modules using temp QUIZ_DB_PATH isolation (no external network calls)
├── docs/                         # INNOVATION_ARCHITECTURE.md, REQUIREMENT_TRACEABILITY.md, TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt
├── prompt_log/                   # Verbatim saved prompts (`01`–`06`, `08`–`13`)
└── screenshots/                  # CAPTURE_GUIDE.md + submission screenshot directory
```

---

## 4. Closed-Loop End-to-End Architecture & Data Flow

```mermaid
flowchart TD
    UPLOAD["1. Course Upload (PDF/DOCX/PPTX/XLSX/MD/TXT/CSV/JSON)<br/>+ Question Bank Import"] --> EXTRACT["2. SHA-256 Dedupe & Extraction<br/>(services/document_ingestion.py -> source_documents)"]
    EXTRACT --> CHUNK["3. Locator-Preserving Chunking & FTS5/Vectors<br/>(source_chunks + source_chunks_fts + chunk_embeddings)"]
    CHUNK --> GALAXY["4. Knowledge Galaxy<br/>(services/knowledge_galaxy.py -> Coverage + Untested Zones)"]

    GALAXY -->|Fill This Gap / Studio Topic| VAL_REQ["QuizRequest Validation (schemas.py)"]
    VAL_REQ -->|Grounded Retrieval (RRF)| RETRIEVE["5. Hybrid FTS5 + Cosine Retrieval<br/>(services/retrieval_service.py)"]
    RETRIEVE --> GEN["6. AI / Mock Generation w/ Style Examples<br/>(llm_service.py / grounded_generator.py)"]
    GEN --> VERIFY["7. Verbatim Evidence Check + 10-Dim Audit<br/>(evidence_service.py + question_auditor.py -> <=1 Rewrite)"]
    VERIFY --> GATE["8. Explicit Faculty Approval Gate<br/>(views/receipts.py -> quiz_workflow='published' + QF-xxxxx)"]

    GATE -->|Published Only| ARENA["9. Student Quiz Runner (Focus / Exam)<br/>(views/arena.py + 3-Rung Hint Ladder + Confidence + Focus Timer)"]
    ARENA --> SCORE["10. Raw Score + Hint-Adjusted Credit + Diagnostics<br/>(scoring.py -> attempts + attempt_answers + attempt_question_diagnostics)"]
    SCORE --> DNA["11. Misconception DNA + Autopsy RAG + Faculty Radar<br/>(services/misconception_service.py -> Explain Mistake / Reteach)"]
    SCORE --> COMPASS["12. Adaptive Compass + Daily 5 Spaced Review<br/>(services/adaptive_service.py -> student_concept_mastery + schedule)"]
    SCORE --> HEALTH["13. Self-Healing Bank Review<br/>(services/item_health_service.py -> question_item_stats + clone repair)"]
    HEALTH -->|Approved Immutable Clone| GALAXY
```

---

## 5. Relational Database Schema (`quiz_app.db`)

Every SQLite connection in `db.get_conn()` sets `sqlite3.Row`, executes `PRAGMA foreign_keys = ON;`, commits or rolls back atomically, and closes cleanly.

### 5.1 Core 5-Table Contract (100% Unchanged Mandatory DDL)

```mermaid
erDiagram
    QUIZZES ||--|{ QUESTIONS : contains
    QUIZZES ||--o{ ATTEMPTS : records
    QUIZZES ||--o{ GENERATION_LOGS : audits
    ATTEMPTS ||--|{ ATTEMPT_ANSWERS : includes
    QUESTIONS ||--o{ ATTEMPT_ANSWERS : answered_by

    QUIZZES {
        INTEGER quiz_id PK
        TEXT subject
        TEXT topic
        TEXT difficulty "CHECK IN ('Easy','Medium')"
        TIMESTAMP created_at "UTC"
    }
    QUESTIONS {
        INTEGER question_id PK
        INTEGER quiz_id FK "CASCADE"
        TEXT question_text
        TEXT option_a
        TEXT option_b
        TEXT option_c
        TEXT option_d
        TEXT correct_option "CHECK IN ('A','B','C','D')"
        TEXT explanation
    }
    ATTEMPTS {
        INTEGER attempt_id PK
        INTEGER quiz_id FK "CASCADE"
        TEXT student_name
        INTEGER score
        INTEGER total_questions
        INTEGER unanswered
        REAL percentage
        TIMESTAMP attempted_at "UTC"
    }
    ATTEMPT_ANSWERS {
        INTEGER attempt_id PK_FK "CASCADE"
        INTEGER question_id PK_FK "CASCADE"
        TEXT selected_option "NULL / CHECK A-D"
        INTEGER is_correct "CHECK IN (0,1)"
    }
    GENERATION_LOGS {
        INTEGER log_id PK
        INTEGER quiz_id FK "CASCADE"
        TEXT mode "CHECK LIVE_LLM/MOCK_MODE/SEED"
        TEXT model_used
        TEXT validation_status
        INTEGER latency_ms
        TEXT raw_json
        TIMESTAMP created_at "UTC"
    }
```

### 5.2 Supplementary Closed-Loop Tables (19 Tables + `source_chunks_fts`)

Idempotently initialized in `db.init_course_brain_db()` alongside core `quizzes`/`questions`/`attempts`/`attempt_answers`/`generation_logs`:
- **Course Brain & Vector Store:** `source_documents`, `source_chunks`, `source_chunks_fts` (SQLite FTS5 `porter unicode61` virtual table), `chunk_embeddings` (strictly tagged by `(provider, model, dimensions, vector_kind)`).
- **Receipts & Workflow Integrity:** `quiz_workflow` (`draft`, `published`, `bank`, `archived` + `QF-xxxxx`), `question_intelligence` (`concept`, `bloom_level`, `provenance`, `review_status`, `evidence_status`, `audit_verdict`, `audit_mode`, `supersedes_question_id`, `is_retired`), `question_evidence` (`ON DELETE RESTRICT` blocking destructive source deletion when citations exist), `question_audits`, `question_receipt_events`.
- **Hint Ladder & Misconception DNA:** `quiz_settings` (`hints_enabled`, `credit_preset`), `attempt_question_diagnostics` (`confidence`, `time_seconds`, `hint_level`, `awarded_credit`, `error_class`, `misconception_id`), `question_misconceptions` (unique `(question_id, option_key)`), `attempt_origin` (`live_demo` vs `seeded_demo`).
- **Adaptive Compass & Self-Healing Bank:** `student_concept_mastery` (`ability_estimate` clamped `[0.05, 0.95]`), `student_review_schedule`, `adaptive_sessions`, `adaptive_session_items`, `question_item_stats`, `question_repair_proposals`, `galaxy_coverage_events`.

---

## 6. Obsidian Academic Design System & Session Isolation

1. **Theme & DOM-Verified Polish:** `.streamlit/config.toml` sets base obsidian/indigo tokens and Google Fonts (`Plus Jakarta Sans` + `JetBrains Mono`). `styles.py` injects concise additive CSS verified against Streamlit `1.68.0` `data-testid` hooks plus `html.escape()`d single-block HTML components (KPI grids with responsive breakpoints at `1180px`/`680px`, SVG score ring, `<mark>` quote highlights, option cards, and hint cards).
2. **Independent Portals & Callbacks:** Faculty (`views/faculty_portal.py`) and Student (`views/student_portal.py`) render completely separate sidebars, banners, and actions via `on_click` callbacks.
3. **Learner & Quiz State Isolation:** Student runner answers live at `st.session_state["student_answers"][student_name][quiz_id][question_id]` alongside `st.session_state["student_diagnostics"][student_name][quiz_id]`. Switching Focus Mode <-> Exam Sheet, switching learners, or switching quizzes never leaks state across learners or assessments.

---

## 7. Error-Handling Matrix

| Failure Scenario | Detection Layer | User-Facing Feedback | Backend / Safety Behavior |
| :--- | :--- | :--- | :--- |
| Blank, symbol-only, oversized, or control-char Subject/Topic | `schemas.py::QuizRequest` | Inline `"Invalid Quiz Parameters"` error (`friendly_errors()`) | Rejected before LLM/Mock invocation or SQLite write |
| Corrupted PDF/DOCX/PPTX/XLSX or scanned image-only PDF | `document_ingestion.py` & `question_bank_import.py` | Clean inline ingestion failure / row-level report; zero fake text | Persisted as `ingestion_status='failed'` or friendly `ValueError` |
| Missing or placeholder `LLM_API_KEY` | `config.has_live_llm()` | Live toggle disabled cleanly; persistent `MOCK MODE` pill & `.env` setup hint | Routes deterministically offline; never silently mislabels Mock as Live |
| API 401 / Timeout / Rate Limit / Connection Error | `llm_service._map_api_exception()` & `grounded_generator.py` | Redacted error alert + `"Switch to Mock Mode & Retry"` CTA | `config.redact_secret()` scrubs tokens (`sk-`, `AIza`, `gsk_`, `nvapi-`, Bearer) |
| Malformed LLM JSON or Pydantic failure | `extract_json()` + `QuizPayload` | Fixed transparently on single repair pass or clean `QuizGenerationError` | At most 1 repair retry in Studio (`LLMService`) and in Receipts (`repair_count <= 1`) |
| Fabricated evidence quote or missing source chunks | `evidence_service.py` + `knowledge_galaxy.py` | `Evidence check failed` / `Grounded Generation Refused` notice | `publish_draft_quiz()` blocks unapproved or unverified grounded questions |
| Deleting source material cited by question receipts | `db.delete_source_document()` (`ON DELETE RESTRICT`) | `"Evidence Integrity Guard"` warning listing citing questions + **Archive** CTA | Foreign-key constraint prevents silent broken citations |
| Unsupported table name in Lab preview | `db.get_table_preview()` | Clean inline preview error | Strictly whitelisted against `ALLOWED_TABLES + COURSE_BRAIN_TABLES` |
| Empty SQLite DB / zero attempts / sparse item stats | All portal views + `item_health_service.py` + `radar.py` | Honest neutral zero states + threshold warnings (`MIN_RADAR_SAMPLE=5`, `MIN_HEALTH_SAMPLE=5`) | Zero fabricated stats, zero premature statistical flags |

---

## 8. Security & Methodological Scope Boundaries

- **Simulated Demo Profiles (No Auth Pretense):** Profiles (`Dr. Ananya Rao`, `Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`, plus 25 seeded demo learners) run in transparent `Demonstration Mode — Simulated Profiles` for single-user classroom demo flows.
- **Privacy & Prompt Injection Defenses:** `<subject_data>`, `<topic_data>`, and `<evidence_chunk>` isolate untrusted user inputs and course documents from system instructions. **Zero student names, scores, confidence ratings, timing telemetry, or attempt records are ever sent to external LLM APIs** (including `Explain my mistake` RAG).
- **Offline Lexical vs Psychometric Disclaimers:** Offline `hashed_tfidf` (256d) is explicitly labeled an `OFFLINE LEXICAL` approximation rather than dense semantic search, vector spaces are strictly isolated (`provider`, `model`, `dimensions`, `vector_kind`), and Adaptive mastery / Bank Health indices are clearly labeled transparent learning-practice heuristics rather than calibrated IRT parameters.
