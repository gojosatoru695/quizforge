# QuizForge AI — Project Report

---

## 1. Problem Statement

University faculty preparing formative assessments frequently face brittle copy-paste workflows or unstructured LLM outputs that violate question schemas, contain duplicate choices, or omit answer explanations. Meanwhile, undergraduate students reviewing concepts benefit from an environment supporting distraction-free single-question pacing alongside full exam views, immediate deterministic grading, and searchable question-level remediation.

**QuizForge AI** resolves both challenges by combining schema-enforced AI quiz generation (with an offline deterministic Mock Mode), transactional SQLite persistence, deterministic scoring and mastery tiers, and transparent database/validation inspection inside a cohesive **Obsidian Academic** Streamlit application.

---

## 2. Features Implemented

- **Workspace 1 — Generate (`views/studio.py`):**
  - Faculty inputs validated via `QuizRequest` before invoking AI/Mock generation or writing to SQLite (`subject` 2–60 chars, `topic` 2–100 chars, at least 2 letters, no control characters; `difficulty` strictly `Easy` or `Medium`; `num_questions` `5`–`10`).
  - Five one-click quick-fill subject presets (**Python Basics**, **SQL Fundamentals**, **Data Structures**, **Operating Systems**, **LLM Fundamentals**) filling editable Subject & Topic values.
  - Supports **Live LLM Mode** (any OpenAI-compatible provider via `.env` with `response_format` fallback, `extract_json()`, and 1-shot schema repair) and clearly badged **MOCK MODE (Demo-Safe)** backed by 120 curated MCQs and 20 parameterized fallback templates.
  - Answer keys remain hidden on preview cards until toggled (**Faculty answer key**); includes expandable **Pydantic JSON & Validation Inspector**, JSON export, and one-click **Launch this quiz** into Student Arena.
- **Workspace 2 — Student Arena (`views/arena.py`):**
  - Quiz selector preselecting launched quizzes, fictional student name input validation, and seamless switching between **Focus Mode** (one-by-one navigation + jump chips) and **Exam Sheet** mode without losing answers (`st.session_state["answers"][quiz_id][question_id]`).
  - Confirmation prompt when unanswered items remain (`Continue answering` / `Submit anyway`), double-submission token guard, SVG Score Ring + KPI cards, Mastery Tier badge (`Mastery >= 85%`, `Proficient >= 65%`, `Needs Revision < 65%`), `All questions` / `Incorrect only` review filtering, Retake reset, and Markdown review report download.
- **Workspace 3 — History & Review (`views/history.py`):**
  - Cohort KPI metrics (`Total Attempts`, `Average Score %`, `Best Subject`, `Quizzes Created`), `All subjects` / `All students` filters, `Attempts Ledger` table with row selection synced to an attempt inspector, full question-level review breakdown, and Markdown downloads.
- **Workspace 4 — Database & Validation Lab (`views/lab.py`):**
  - Live SQLite file health cards, 5-table counts, expandable column/constraint/index inspection, Entity-Relationship diagram (`st.graphviz_chart`), allowlisted table previews, 6 built-in Pydantic fault scenarios (`FAILED AS EXPECTED`), and a raw output **Parser Lab** (`Good JSON`, `Code-fenced JSON`, `Broken JSON`).

---

## 3. Application Architecture / Workflow

The application cleanly separates Streamlit UI views from business, validation, scoring, AI orchestration, and persistence layers:

```mermaid
flowchart LR
    U[Faculty / Student UI<br/>app.py + views/*.py] --> V[Pydantic v2<br/>schemas.py]
    V --> L[Generation Service<br/>llm_service.py + llm_prompts.py]
    L -->|API Key Configured| API[OpenAI-Compatible Endpoint]
    L -->|Demo-Safe / Fallback| MB[Curated & Template Engine<br/>mock_bank.py + 5 JSON Banks]
    API --> V
    MB --> V
    V --> DB[(SQLite: quiz_app.db<br/>db.py — 5 Tables + FK Cascade)]
    DB --> ARENA[Student Arena<br/>views/arena.py]
    ARENA --> SCORE[Deterministic Scorer<br/>scoring.py]
    SCORE --> DB
    DB --> HIST[History & DB Lab<br/>views/history.py & views/lab.py]
```

Full module details, data flows, error matrices, and security boundaries are documented in [ARCHITECTURE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/ARCHITECTURE.md).

---

## 4. Database Design

`db.py` manages `quiz_app.db` (or `QUIZ_DB_PATH` during test isolation) with `PRAGMA foreign_keys = ON;` executed on every connection and three indexes (`idx_questions_quiz_id`, `idx_attempts_quiz_id`, `idx_attempt_answers_attempt_id`).

### 4.1 Five-Table Relational Schema

1. **`quizzes`**: `quiz_id INTEGER PRIMARY KEY AUTOINCREMENT`, `subject TEXT NOT NULL`, `topic TEXT NOT NULL`, `difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium'))`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
2. **`questions`**: `question_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `question_text TEXT NOT NULL`, `option_a TEXT NOT NULL`, `option_b TEXT NOT NULL`, `option_c TEXT NOT NULL`, `option_d TEXT NOT NULL`, `correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D'))`, `explanation TEXT NOT NULL`
3. **`attempts`**: `attempt_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `student_name TEXT NOT NULL`, `score INTEGER NOT NULL`, `total_questions INTEGER NOT NULL`, `unanswered INTEGER NOT NULL DEFAULT 0`, `percentage REAL NOT NULL`, `attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
4. **`attempt_answers`**: `attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D'))`, `is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1))`, `PRIMARY KEY(attempt_id, question_id)`
5. **`generation_logs`**: `log_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `mode TEXT NOT NULL CHECK(mode IN ('LIVE_LLM','MOCK_MODE','SEED'))`, `model_used TEXT`, `validation_status TEXT`, `latency_ms INTEGER`, `raw_json TEXT`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`

### 4.2 Entity-Relationship Diagram

```mermaid
erDiagram
    QUIZZES ||--|{ QUESTIONS : contains
    QUIZZES ||--o{ ATTEMPTS : records
    QUIZZES ||--o{ GENERATION_LOGS : audits
    ATTEMPTS ||--|{ ATTEMPT_ANSWERS : stores
    QUESTIONS ||--o{ ATTEMPT_ANSWERS : evaluated_in
```

---

## 5. Screenshots

Submission PNG screenshots are mapped to the following exact file slots inside `screenshots/`. Automated Playwright screen capture was stopped by host user takeover (`[BROWSER_USER_TAKEOVER]`) after opening `http://localhost:8501`; exact manual capture steps are ready in [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md).

| Evidence Slot | Required Filename | Expected Visual Content | Status |
| :--- | :--- | :--- | :--- |
| App Launched | `screenshots/01_app_running.png` | Generate Studio with expanded quiet left sidebar (`OBSIDIAN ACADEMIC`, Engine badge) & onboarding cards | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Database Tables | `screenshots/02_database_tables_created.png` | Database & Validation Lab status cards, 5-table counts, Schema Overview & Live Preview | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Generated Quiz | `screenshots/03_quiz_generated.png` | Metadata pills (`MOCK MODE`, `Pydantic v2 Validated ✓`, latency, Quiz ID), action row & MCQ cards | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Schema Validated | `screenshots/04_structured_question_valid.png` | Faculty Answer Key toggled ON + expanded Pydantic JSON & Validation Inspector | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Focus Mode Runner | `screenshots/05_take_quiz_focus_mode.png` | Student Arena in Focus Mode showing jump chips, `2 / 5 answered` bar & indigo option card | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Score Dashboard | `screenshots/06_quiz_submitted_score.png` | Assessment Results SVG Score Ring, KPI cards, Mastery Tier badge & accuracy bar | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Incorrect Only Filter | `screenshots/07_review_incorrect_only.png` | Review breakdown filtered to show only missed & unanswered questions with explanations | Pending manual capture (`CAPTURE_GUIDE.md`) |
| History Review | `screenshots/08_history_review.png` | Cohort KPIs, Subject/Student filters, Attempts Ledger & detailed past attempt review | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Input Validation Guard | `screenshots/09a_input_validation_error.png` | Inline `Invalid Quiz Parameters` alert triggered on blank Subject input with 0 DB writes | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Pydantic Failure Lab | `screenshots/09b_pydantic_failure_lab.png` | Validation Lab rejecting malformed test payloads with `FAILED AS EXPECTED` table | Pending manual capture (`CAPTURE_GUIDE.md`) |

---

## 6. Prompts Used

All prompts across architecture setup, Pydantic/LLM/Mock design, SQLite/scoring/seeding, Obsidian Academic shell & UI repair, workspace implementations, and final QA hardening are archived verbatim in `prompt_log/` (`01`–`06`, `08`–`12`) and summarized in [PROMPT_HISTORY.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/PROMPT_HISTORY.md).

---

## 7. Testing Performed

### 7.1 Automated `pytest` Suite (`98 passed` in `pytest -v`)

Recorded verbatim in [pytest_output.txt](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/evidence/pytest_output.txt):

| Test Module | Coverage Scope | Result |
| :--- | :--- | :--- |
| `tests/test_schemas.py` | 5–10 item bounds, `Easy`/`Medium` only, option deduplication, letter normalization, field bounds, `friendly_errors()` | **PASS** |
| `tests/test_mock_engine.py` | All 5 subjects × 2 difficulties × counts (5, 7, 10), full audit of 120 curated items, seeded shuffling, `Deadlocks` tag ranking, template fallback | **PASS** |
| `tests/test_llm_service.py` | Fake OpenAI client: clean JSON, code fences, single repair retry (`attempts == 2`), exhausted failure, missing key `MOCK_MODE`, auth/timeout/rate-limit/connection redaction & `caplog` audit | **PASS** |
| `tests/test_db.py` | Exact 5-table schema/PK/FK/CHECKs/indexes, `PRAGMA foreign_keys = ON`, CASCADE deletes, `save_quiz` rollback atomicity, `NULL` unanswered persistence, whitelist enforcement, seed idempotency | **PASS** |
| `tests/test_scoring.py` | 100%, partial, 0%, all-unanswered, 1-decimal rounding, Mastery/Proficient thresholds (85 / 65), empty quiz edge case, Markdown report export | **PASS** |
| `tests/test_app_smoke.py` | Empty & seeded DB startup across all 4 workspaces, blank subject guard, live LLM failure -> Switch to Mock recovery, sidebar active nav, studio preset pills | **PASS** |
| `tests/test_generate_studio.py` | End-to-end Generate Studio validation, 5 presets, deadlocks relevance, Faculty answer key toggle, JSON export, schema inspector, Launch handoff | **PASS** |
| `tests/test_student_arena_e2e.py` | Full 16-step Arena journey (Focus -> nav away/back -> Exam Sheet -> unanswered confirm -> double-submit token guard -> Results -> Incorrect filter -> History -> Retake -> quiz isolation) | **PASS** |
| `tests/test_history_lab_seed.py` | History empty states, filters, attempt review, Lab fault scenarios, Parser Lab samples, DB preview, seed distribution & cohort spread | **PASS** |

### 7.2 QA & Security Audit Matrix

- **UI QA Matrix (`AppTest`, 35/35 PASS):** All 5 core subjects × Easy/Medium in Studio, 6 Validation Lab scenarios, 3 Parser Lab samples, 5 table previews, adversarial inputs (whitespace, symbols, oversized strings, emoji + `<script>` XSS, SQL injection strings, Student Name XSS escaping), empty DB states, and seed idempotency. Detailed table in [TEST_REPORT.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/docs/TEST_REPORT.md).
- **Security Audit (9/9 PASS):** Verified `.env` and `quiz_app.db` untracked, `.gitignore` rules, empty `.env.example` secret field, 0 credential patterns in tracked files, 0 `eval`/`exec`/JS injections, parameterized SQL with allowlisted previews, unique widget keys, and 0 raw UI tracebacks.
- **Unresolved / Blocked Outside Offline Test Harness:** Live Chromium visual inspection/PNG screenshot capture (`[BROWSER_USER_TAKEOVER]`) and remote paid LLM HTTP calls (`.env` unconfigured) remain blocked for manual completion.

---

## 8. Limitations and Future Improvements

- **Single-User Local Execution:** No authentication or instructor/student RBAC is implemented; SQLite serves local classroom/evaluation runs rather than concurrent distributed deployments.
- **Unseen Custom Subject Granularity:** When running in Mock Mode without an API key, subjects outside the 5 curated JSON banks fall back to 20 generic methodological templates rather than domain-specific trivia.
- **Live Browser & Paid LLM Verification:** Multi-provider live API benchmarking (OpenAI, Gemini, Groq, OpenRouter) and multi-viewport manual screenshots can be executed once a provider key is set in `.env` and [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md) is followed.
- **Future Enhancements:** Timed countdown assessments, Moodle/QTI XML export, multi-quiz topic analytics charts, and question-bank CSV/JSON import for faculty.

---

## 9. Learning Outcomes

- Enforced strict Pydantic v2 boundary contracts so malformed LLM JSON or adversarial UI inputs fail early with actionable, redacted diagnostics.
- Prevented Streamlit state loss across hidden Focus Mode widgets by separating persistent `st.session_state["answers"][quiz_id]` state from transient widget keys and guarding attempt writes with idempotency tokens.
- Grounded custom Streamlit theming cleanly in `.streamlit/config.toml` and DOM-verified CSS selectors, avoiding fragile framework overrides while preserving crisp dark-mode contrast and keyboard focus states.
- Designed modular layers (`schemas`, `llm_service`, `mock_bank`, `scoring`, `db`) enabling 98 fast, deterministic offline tests with temporary SQLite isolation (`QUIZ_DB_PATH`).
