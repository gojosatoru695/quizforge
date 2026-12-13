# QuizForge AI — Project Report

---

## 1. Problem Statement

University faculty designing formative assessments need a dependable platform to generate syllabus-aligned multiple-choice questions, ground questions in course readings with verifiable citations, inspect distractor misconceptions, and monitor bank reliability—without brittle LLM JSON failures or hallucinated answers reaching students. Conversely, undergraduates need a focused assessment space with transparent progressive scaffolding, honest mistake explanations linked back to course notes, targeted adaptive revision, and zero spoilers prior to submission.

**QuizForge AI** delivers this complete closed loop inside one **Obsidian Academic** Streamlit application featuring separated **Faculty Portal** and **Student Portal** interfaces backed by Python `3.10+`, Pydantic v2, provider-independent OpenAI-compatible SDK integration, hybrid SQLite `FTS5` + vector retrieval, and a backward-compatible SQLite database (`quiz_app.db`).

---

## 2. Features Implemented

- **Role Selection Entry (`views/role_gate.py`):** Clean entry gate (*"Welcome to QuizForge AI"*) badged `Demonstration Mode — Simulated Profiles` allowing instant switching between **Faculty Portal** and **Student Portal** without losing database or session state.
- **Faculty Portal (`views/faculty_portal.py` — 9 Workspaces):**
  - **Overview (`views/faculty_catalog.py`):** Live SQLite cohort KPIs, most-attempted quizzes, lowest-accuracy topics, and quick create/preview/seed controls.
  - **Create Quiz (`views/faculty_builder.py` + `views/receipts.py`):** Four authoring/review workflows: **AI Quiz Generator** (5 subject presets, Live LLM / Mock Mode switch, editable draft preview, schema inspector), **Course-Grounded (Receipts)** (Course Brain chunk retrieval, Bloom & question style controls, non-duplicate few-shot style examples, verbatim `evidence_quote` verification, 10-dimension Independent Auditor with at most 1 controlled rewrite), **Manual Quiz Builder** (add/edit/duplicate/reorder/delete MCQs, distractor misconception fields, live preview, join code `QF-xxxxx`), and **Receipts & Approval** (highlighted verbatim quotes, `Exclude Rejected & Publish Approved`, immutable cloning when editing attempted items).
  - **Course Brain & Knowledge Galaxy (`views/course_brain.py`):** Multi-format course ingestion (`PDF`, `DOCX`, `PPTX`, `XLSX`, `TXT`, `MD`, `CSV`, `JSON`) with SHA-256 deduplication, `ON DELETE RESTRICT` citation protection, row-level Question Bank import with duplicate detection, interactive Plotly **Knowledge Galaxy** (PCA/lexical map, Coverage Heatmap, Coverage Audit History, Duplicate Clusters, `Fill This Gap`), and **Retrieval Inspector**.
  - **Question Bank + Self-Healing Bank (`views/faculty_catalog.py`, `views/bank_health.py`):** Search/filter bank items cleanly + **Bank Health & Self-Healing** tab flagging sparse/dead distractors, difficulty mismatches, and cautious mis-key traps with side-by-side non-destructive clone repair approvals.
  - **My Quizzes & Assignments (`views/faculty_catalog.py`):** Preview, duplicate, export JSON, copy join codes (`QF-xxxxx`), publish drafts, or delete quizzes via 2-step confirmation cascade.
  - **Results & Analytics (`views/history.py`):** Multi-filter cohort ledger (`Student`, `Subject`, `Quiz`, `Difficulty`), `Subject & Quiz Breakdown`, `Incorrect-Question Analysis`, aggregate Hint Ladder stats, `.md` attempt review exports, and `.csv` analytics exports.
  - **Misconception Radar (`views/radar.py`):** Cohort distractor misconception hotspots gated by `MISCONCEPTION_RADAR_MIN_SAMPLE=5`, distinguishing seeded vs live demo cohorts, `Create Reteach Quiz` (reusing bank items first -> Receipts draft), and downloadable Insight Report (`.md`).
  - **Database & Validation Lab (`views/lab.py`):** Live status, 5 core + 19 supplementary SQLite tables & `FTS5` check, Graphviz ER diagram, allowlisted table previews, 6 adversarial Pydantic failure scenarios, and `extract_json` Parser Lab.
- **Student Portal (`views/student_portal.py`, `views/arena.py`, `views/adaptive_arena.py` — 8 Workspaces):**
  - **Home & Discover Quizzes:** Private profile greeting (`Aarav Sharma` + 5 fictional demo learners), published-only catalog filtering, and **Join Quiz** code entry (`QF-xxxxx`) with zero pre-submit answer leakage.
  - **My Assessments & My Results:** **Focus Mode** and **Exam Sheet** runners preserving per-student, per-quiz answers across switches; optional 3-rung grounded **Hint Ladder** (`Concept Nudge`, `[_____]` masked `Source Passage`, 2-option `Elimination Help`) with non-stacking partial credit (`Standard` / `Gentle` / `Strict`); optional Confidence check (`Guess`, `Sure`, `Certain`) and Focus timer; **Raw Score** alongside **Hint-Adjusted Score**; **Personal Mistake Autopsy** + cited `Explain my mistake` RAG; SVG score ring; retake reset; `.md` download.
  - **Adaptive Practice & Daily 5:** Explicit opt-in bounded Elo/Rasch-inspired adaptive practice over approved/published non-retired questions (no repeats, plain-language next-question reason, Mastery Path micro-lessons) + due **Daily 5** spaced-repetition queue (honest empty state when 0 due).
  - **Attempt History & My Progress:** Private attempt review ledger, longitudinal subject trends, and grounded **Personal Study Report (.md)**.

---

## 3. Application Architecture / Workflow

Business logic is strictly decoupled from Streamlit UI components inside modular core & `services/` modules:

```mermaid
flowchart LR
    GATE[Role Selection<br/>views/role_gate.py] --> FAC[Faculty Portal<br/>builder/course_brain/receipts/catalog/radar/history/lab]
    GATE --> STU[Student Portal<br/>student_portal/arena/adaptive_arena]
    FAC --> BRAIN[Course Brain & RAG<br/>ingestion/chunking/embeddings/vector_store/retrieval]
    FAC --> VAL[Pydantic v2 + Auditor<br/>schemas.py + evidence_service + question_auditor]
    VAL --> LLM[AI / Mock Engines<br/>llm_service + grounded_generator + mock_bank]
    VAL --> DB[(SQLite: quiz_app.db<br/>5 Core + 19 Supplementary Tables + FTS5)]
    DB --> STU
    STU --> LOOP[Hints + Signals + DNA + Adaptive<br/>hint_service + misconception_service + adaptive_service]
    LOOP --> SCORE[Scoring & Health<br/>scoring.py + item_health_service.py]
    SCORE --> DB
    DB --> FAC
```

Full module maps, sequence diagrams, error-handling tables, and privacy/security boundaries are documented in [ARCHITECTURE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/ARCHITECTURE.md).

---

## 4. Database or Knowledge-Base Design

`db.py` manages `quiz_app.db` (or temp `QUIZ_DB_PATH` during tests) with `PRAGMA foreign_keys = ON;` on every connection.

### 4.1 Five Mandatory Core Tables (Unchanged Schema & Constraints)

1. **`quizzes`**: `quiz_id INTEGER PRIMARY KEY AUTOINCREMENT`, `subject TEXT NOT NULL`, `topic TEXT NOT NULL`, `difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium'))`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
2. **`questions`**: `question_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `question_text TEXT NOT NULL`, `option_a TEXT NOT NULL`, `option_b TEXT NOT NULL`, `option_c TEXT NOT NULL`, `option_d TEXT NOT NULL`, `correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D'))`, `explanation TEXT NOT NULL`
3. **`attempts`**: `attempt_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `student_name TEXT NOT NULL`, `score INTEGER NOT NULL`, `total_questions INTEGER NOT NULL`, `unanswered INTEGER NOT NULL DEFAULT 0`, `percentage REAL NOT NULL`, `attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
4. **`attempt_answers`**: `attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D'))`, `is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1))`, `PRIMARY KEY(attempt_id, question_id)`
5. **`generation_logs`**: `log_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `mode TEXT NOT NULL CHECK(mode IN ('LIVE_LLM','MOCK_MODE','SEED'))`, `model_used TEXT`, `validation_status TEXT`, `latency_ms INTEGER`, `raw_json TEXT`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`

### 4.2 Supplementary Closed-Loop Tables (19 Tables + FTS5)

Supplementary tables migrate idempotently in `db.init_course_brain_db()`: `source_documents`, `source_chunks` (+ `source_chunks_fts` FTS5 index), `chunk_embeddings`, `quiz_workflow`, `question_intelligence`, `question_evidence` (`ON DELETE RESTRICT` protecting cited sources), `question_audits`, `question_receipt_events`, `quiz_settings`, `attempt_question_diagnostics`, `question_misconceptions`, `attempt_origin`, `student_concept_mastery`, `student_review_schedule`, `adaptive_sessions`, `adaptive_session_items`, `question_item_stats`, `question_repair_proposals`, and `galaxy_coverage_events`.

---

## 5. Screenshots

All **13 submission PNG screenshots** are saved under `screenshots/` and visually verified via headless Chrome (`1440×900`, plus responsive `1000×800` viewport checks confirming zero horizontal overflow and zero console/page errors; reproducible via [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md)):

| Evidence Slot | Captured Filename | Verified Workspace & Visual Content | Status |
| :--- | :--- | :--- | :--- |
| App & Role Entry | [01_app_running.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/01_app_running.png) | **Welcome to QuizForge AI** entry gate displaying Faculty & Student Portal cards (`1440×900`) | **Captured & Verified** |
| Database Tables | [02_database_tables_created.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/02_database_tables_created.png) | Faculty **Database & Validation Lab** (5 core tables status, Schema Overview expanded, live status cards) | **Captured & Verified** |
| Course Brain & Galaxy | [03a_course_brain_galaxy.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/03a_course_brain_galaxy.png) | **Knowledge Galaxy** Plotly constellation, Topic Coverage Breakdown, FTS5 status & `Fill This Gap` | **Captured & Verified** |
| Receipts & Quality Audit | [03b_receipts_and_audit.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/03b_receipts_and_audit.png) | **Receipts & Approval Queue** with cited source quote highlight, source locator, `Approve` / `Edit & Approve` & draft MCQ card | **Captured & Verified** |
| Generated & Published Quiz | [03_quiz_generated.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/03_quiz_generated.png) | `Assessment Published · QF-00022`, Join Code chip, `Student Preview Mode` KPIs & crisp styled MCQ options | **Captured & Verified** |
| Schema Validated | [04_structured_question_valid.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/04_structured_question_valid.png) | `MOCK MODE (Demo-Safe)` / `Pydantic v2 Validated ✓` pills & expanded `Pydantic JSON & Validation Inspector` | **Captured & Verified** |
| Student Focus Mode + Hints | [05_take_quiz_focus_mode.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/05_take_quiz_focus_mode.png) | **Student Portal** Focus Mode runner (`3 / 5 answered`, `60%` progress bar, jump chips, radio card, confidence pills, hint toggle) | **Captured & Verified** |
| Results & Score Breakdown | [06_quiz_submitted_score.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/06_quiz_submitted_score.png) | **My Assessments** post-submit summary (`2 / 5 correct · Raw Score (40.0%)`, SVG score ring, Raw vs Hint-Adjusted KPIs, `Download Review Report`) | **Captured & Verified** |
| Incorrect Only Filter | [07_review_incorrect_only.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/07_review_incorrect_only.png) | Results filtered to `Incorrect only` (`Q02 × Incorrect`, red selected vs mint correct choice, explanation, next action & `Explain my mistake`) | **Captured & Verified** |
| Analytics & History Review | [08_history_review.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/08_history_review.png) | Faculty **Results & Analytics** filters, cohort KPI bento cards (`38` attempts, `57.5%` avg), CSV export & live ledger | **Captured & Verified** |
| Adaptive Practice Compass | [08b_adaptive_and_bank_health.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/08b_adaptive_and_bank_health.png) | Student **Adaptive Practice Compass** HUD (`Concept Focus`, `Mastery Band`, `Session Progress`, `Next-Question Rationale`) | **Captured & Verified** |
| Input Validation Guard | [09a_input_validation_error.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/09a_input_validation_error.png) | Blank-Subject guard inside **Create Quiz** showing inline `Invalid Quiz Parameters: Subject: cannot be blank` banner | **Captured & Verified** |
| Pydantic Failure Lab | [09b_pydantic_failure_lab.png](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/09b_pydantic_failure_lab.png) | Faculty **Validation Lab** showing `FAILED AS EXPECTED` (`1 violation(s) caught`) dataframe & zero DB corruption | **Captured & Verified** |

---

## 6. Prompts Used

All engineering prompts follow the 5-stage rubric in [PROMPT_HISTORY.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/PROMPT_HISTORY.md) and are stored verbatim under `prompt_log/`:

1. **Prompt 1 — Requirement Analysis & Role Definition (`01_requirement_analysis.md`):** Established the Principal AI Engineer & UI/UX Architect persona, locked Python `3.10+`/Streamlit/SQLite/Pydantic v2 stack rules, `.gitignore` secret protection, `.env.example`, and traced requirements into `ARCHITECTURE.md`.
2. **Prompt 2 — System Prompt / Workflow / Schema Design (`02_schema_llm_mock.md`):** Crafted the delimited lecturer `SYSTEM_PROMPT` (`<subject_data>` / `<topic_data>`), strict Pydantic v2 MCQ contracts (`QuizRequest`, `QuizPayload`, `MCQItem`), 1-shot repair prompt (`build_repair_prompt()`), and 5-subject Mock Mode engine (`mock_bank.py`).
3. **Prompt 3 — Database / Knowledge-Base Design (`03_database_scoring_seed.md`):** Designed `quiz_app.db` preserving exact `quizzes` and `questions` columns with `PRAGMA foreign_keys = ON`, normalized attempt diagnostics, pure deterministic scoring (`scoring.py`), and `seed_db.py` cohort data.
4. **Prompt 4 — Application & Feature Generation (`04`, `05`, `08`–`11`):** Constructed the Obsidian Academic dual-portal UI (`views/`), Course Brain hybrid retrieval + Knowledge Galaxy, Receipts evidence verification + auditor, Hint Ladder, Misconception DNA, Adaptive Compass + Self-Healing Bank, and OpenAI-compatible Live LLM integration (including local Ollama).
5. **Prompt 5 — Testing, Debugging & Improvement (`06`, `12`, `13`):** Built `18` automated `pytest` + `AppTest` modules (`157` passing cases), hardened hidden-widget session isolation, resolved callback timing bugs, and reconciled documentation & submission artifacts.

---

## 7. Testing Performed

### 7.1 Sample Test Data Matrix (All 5 Core Subjects × Easy & Medium)

Verified deterministically across curated bank seeding ([seed_db.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/seed_db.py)), [test_mock_engine.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/tests/test_mock_engine.py) (`120` MCQs audited), and live Ollama (`llama3.2:latest`) end-to-end validation:

| Subject | Easy Difficulty | Medium Difficulty | Question Bank Size |
| :--- | :--- | :--- | :--- |
| **Python Basics** | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 24 curated MCQs |
| **SQL Fundamentals** | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 24 curated MCQs |
| **Data Structures** | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 24 curated MCQs |
| **Operating Systems** | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 24 curated MCQs |
| **LLM Fundamentals** | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 5–10 MCQs validated (`test_mock_engine.py`, Seeded) | 24 curated MCQs |

### 7.2 Automated `pytest` + `AppTest` Suite (`157 passed` across `18` Modules)

Full run log saved in [pytest_output.txt](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/evidence/pytest_output.txt):

| Test Module | Coverage Scope | Result |
| :--- | :--- | :--- |
| `tests/test_schemas.py` | 5–10 question bounds, `Easy`/`Medium` only, option dedup, key normalization, `friendly_errors()` | **PASS** |
| `tests/test_mock_engine.py` | All 5 subjects × 2 difficulties × counts (5, 7, 10), 120-item bank audit, Deadlocks ranking, templates | **PASS** |
| `tests/test_llm_service.py` | Mocked OpenAI client: JSON, fences, 1-shot repair (`attempts==2`), 401/timeout/rate-limit secret redaction | **PASS** |
| `tests/test_db.py` | Mandatory 5-table PRAGMA contract, `PRAGMA foreign_keys = ON`, CASCADE, rollback atomicity, seed idempotency | **PASS** |
| `tests/test_scoring.py` | 100%/partial/0%/unanswered grading, Mastery/Proficient thresholds, Markdown report exports | **PASS** |
| `tests/test_app_smoke.py` | Role Gate, empty & seeded DB rendering, blank subject guard, Live error -> Switch to Mock, independent nav | **PASS** |
| `tests/test_generate_studio.py` | AI generator -> draft review edits -> publish, presets, answer key toggle, JSON export, XSS escaping | **PASS** |
| `tests/test_student_arena_e2e.py` | Focus <-> Exam persistence, unanswered confirm, double-submit guard, cross-quiz & profile isolation | **PASS** |
| `tests/test_history_lab_seed.py` | Faculty Analytics filters, breakdowns, Lab fault/parser presets, seed cohort balance | **PASS** |
| `tests/test_portals_e2e.py` | Portal switching w/o data loss, Manual Builder -> join code -> Student submit -> Faculty Analytics | **PASS** |
| `tests/test_course_brain_ingestion.py` | PDF/DOCX/PPTX/XLSX/TXT/MD/CSV/JSON parsers, scanned/partial PDF rules, SHA-256 dedupe, `RESTRICT` guard | **PASS** |
| `tests/test_course_brain_retrieval.py` | Separate `EMBEDDING_*` vs `LLM_*` config, incompatible model/dim refusal, RRF + FTS5-missing SQL fallback | **PASS** |
| `tests/test_question_bank_and_galaxy.py` | Row-level bank import (CSV/XLSX/JSON), dupe flags, PCA stability, Fill-This-Gap 0-chunk refusal & UI | **PASS** |
| `tests/test_receipts.py` | Exact-substring highlights, 10-dimension auditor (`RULE-BASED` vs AI blockers), 1-rewrite cap, immutable clones | **PASS** |
| `tests/test_hint_ladder.py` | Rungs 1–3 grounding, `[_____]` masking, anti-leak replacement, non-stacking credit presets, pause-aware timer | **PASS** |
| `tests/test_misconception_dna.py` | Distractor verification (`unclassified` guard), 5 signals, RAG Explain Mistake (`0` PII), Radar thresholds | **PASS** |
| `tests/test_adaptive_and_healing.py` | Bounded heuristic mastery, no-repeat selection, Daily 5 scheduling, item-health traps & immutable repair, Galaxy refresh | **PASS** |
| `tests/test_closed_loop_qa.py` | Pre-existing populated 5-table migration idempotence, corrupt upload & XSS filename safety, rejected-item detachment, full 32-step closed loop, empty & gap-fill LLM error recovery `AppTest` | **PASS** |

Detailed verification status—covering both the `157` offline `pytest` assertions and live headless Chrome viewport/screenshot checks (`1440×900` & `1000×800`, `0` console/page errors)—plus external remote-provider key notes is recorded in [TEST_REPORT.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/docs/TEST_REPORT.md).

---

## 8. Limitations and Future Improvements

- **Simulated Local Profiles:** Role/student switching serves local university demonstration workflows without password/SSO authentication or multi-user lock concurrency.
- **No OCR on Image-Only PDFs:** Scanned PDF pages cleanly report `no extractable text` rather than running OCR (`tesseract`/vision) to avoid silent text hallucination.
- **Offline Lexical Retrieval Trade-Off:** Without explicit `EMBEDDING_*` provider keys, `256d hashed_tfidf` handles keyword/morphology overlaps cleanly but cannot capture semantic synonyms without FTS5/neural vectors.
- **Practice Heuristic Disclaimer:** Adaptive mastery estimates (`[0.05, 0.95]`) and item-health flags use transparent local heuristics rather than formal IRT parameter calibration.
- **Future Enhancements:** Add optional OCR pipeline, SSO/OAuth roles, QTI LMS export, and external dense vector batch workers.

---

## 9. Learning Outcomes

- Engineered a full closed-loop educational AI system spanning grounded ingestion, RAG verification, independent auditing, scaffolded student hints, misconception diagnostics, adaptive practice, and self-healing bank repair on top of a backward-compatible SQLite database.
- Enforced strict trust and privacy boundaries: delimited untrusted sources/prompts, exact-substring evidence verification (`ON DELETE RESTRICT`), faculty approval gates, immutable historical attempts, and zero student PII exposure to external LLM APIs.
- Hardened Streamlit state management against hidden-widget drops, session-state mutation timing errors, corrupt binary uploads, and small-sample analytics pitfalls using comprehensive `pytest` + `AppTest` verification.
