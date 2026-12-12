# QuizForge AI — Project Report

---

## 1. Problem Statement

University faculty preparing formative assessments need a reliable way to author schema-consistent multiple-choice questions—whether AI-assisted or handwritten—audit question banks, and evaluate student comprehension without fragile LLM formatting failures. Conversely, undergraduate students need a focused, distraction-free learning portal where they can discover quizzes or enter join codes, read instructions without premature answer spoilers, choose single-question or exam-sheet pacing cleanly, and review their own missed concepts.

**QuizForge AI** bridges both roles cleanly inside one **Obsidian Academic** Streamlit platform powered by two dedicated portals (**Faculty Portal** and **Student Portal**) over a shared, normalized 5-table SQLite database (`quiz_app.db`), strict Pydantic v2 contracts, provider-independent OpenAI-compatible Live LLM + deterministic Mock generation, and deterministic scoring.

---

## 2. Features Implemented

- **Role Selection Entry (`views/role_gate.py`):** Opening entry screen (*"Welcome to QuizForge AI"*) with **Faculty Portal** and **Student Portal** cards, `Demonstration Mode — Simulated Profiles` transparency badge, and persistent **Switch Portal** sidebar actions preserving all database and session states.
- **Faculty Portal (`views/faculty_portal.py` — 7 Workspaces):**
  - **Overview (`views/faculty_catalog.py`):** Live cohort KPIs (`Active Quizzes`, `Total Questions`, `Student Attempts`, `Cohort Average`), most-attempted assessments, lowest-accuracy topics, and direct links to authoring or analytics.
  - **Create Quiz (`views/faculty_builder.py`):** **AI Quiz Generator** (5 subject presets, Live LLM / Demo-Safe Mock toggle, interactive editable review draft before publish, `Pydantic JSON & Validation Inspector`, JSON export) alongside a full **Manual Quiz Builder** supporting optional description authoring, add/edit/duplicate/reorder/delete question management, live preview toggle, Pydantic validation, and deterministic join code publication (`QF-xxxxx`).
  - **Question Bank (`views/faculty_catalog.py`):** Read-only filterable bank across all SQLite questions with **Copy to Manual Draft** cloning so existing published quizzes stay immutable.
  - **My Quizzes & Assignments (`views/faculty_catalog.py`):** Preview, duplicate, export JSON, copy deterministic join codes (`QF-00001`), inspect submission counts, or delete quizzes cleanly (2-step confirmation cascade).
  - **Results & Analytics (`views/history.py`):** Multi-dimensional filters (Student, Subject, Quiz, Difficulty), `Subject & Quiz Breakdown`, `Incorrect-Question Analysis`, per-attempt question breakdowns (`All questions` / `Incorrect only`), `.md` attempt review exports, and `.csv` analytics exports.
  - **Database & Validation Lab (`views/lab.py`):** Faculty-only inspector exposing live SQLite row counts, 5-table schema details, ER DOT diagram, allowlisted table previews, 6 adversarial Pydantic fault scenarios (`FAILED AS EXPECTED`), and raw LLM JSON `extract_json` testing.
- **Student Portal (`views/student_portal.py` + `views/arena.py` — 6 Workspaces):**
  - **Home:** Personal dashboard for the active fictional learner (`Aarav Sharma` default + 5 profiles), learner KPIs, recent score, recommended practice, and suggested revision topics.
  - **Discover Quizzes & Join Code:** Catalog browsing by category/keyword without exposing answer keys, plus **Join Quiz** code resolution (`QF-00012` / `12`).
  - **My Assessments & Results:** Assessment Instructions screen -> Focus Mode or Exam Sheet runner with nested per-student & per-quiz answer persistence (`st.session_state["student_answers"][student][quiz_id]`), unanswered confirmation, duplicate-submit token guard, SVG Score Ring, Mastery Tier badge (`Mastery >= 85%`, `Proficient >= 65%`, `Needs Revision < 65%`), `Incorrect only` review, retake reset, and `.md` download.
  - **Attempt History & My Progress:** Learner-private historical attempt table, detailed question remediation, subject mastery averages, and topic revision guidance.

---

## 3. Application Architecture / Workflow

UI views cleanly delegate validation, AI orchestration, scoring, and SQLite access to isolated core modules:

```mermaid
flowchart LR
    GATE[Role Selection<br/>views/role_gate.py] --> FAC[Faculty Portal<br/>faculty_portal/builder/catalog/history/lab.py]
    GATE --> STU[Student Portal<br/>student_portal/arena.py]
    FAC --> VAL[Pydantic v2<br/>schemas.py]
    VAL --> LLM[Generation Service<br/>llm_service.py + llm_prompts.py]
    LLM -->|API Key Set| API[OpenAI-Compatible Endpoint]
    LLM -->|Demo / Fallback| MB[Curated & Template Engine<br/>mock_bank.py + 5 JSON Banks]
    API --> VAL
    MB --> VAL
    VAL --> DB[(SQLite: quiz_app.db<br/>db.py — 5 Tables + FK Cascade)]
    DB --> STU
    STU --> SCORE[Deterministic Scorer<br/>scoring.py]
    SCORE --> DB
    DB --> FAC
```

Complete module breakdowns, flowcharts, error-handling matrices, and security boundaries are documented in [ARCHITECTURE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/ARCHITECTURE.md).

---

## 4. Database Design

`db.py` manages `quiz_app.db` (or `QUIZ_DB_PATH` during pytest runs) with `PRAGMA foreign_keys = ON;` on every connection and three indexes (`idx_questions_quiz_id`, `idx_attempts_quiz_id`, `idx_attempt_answers_attempt_id`). Join codes (`QF-00001`) derive deterministically from `quiz_id`, and optional Faculty manual descriptions store safely inside `generation_logs.raw_json` so mandatory table definitions never mutate.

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

Submission PNG screenshots belong in `screenshots/`. Automated browser capture was not re-run following the Dual-Portal transformation; follow [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md) against `http://localhost:8501` to capture all 10 PNGs (covering both Faculty and Student portals) on disk:

| Evidence Slot | Required Filename | Expected Visual Content | Status |
| :--- | :--- | :--- | :--- |
| App & Role Entry | `screenshots/01_app_running.png` | **Welcome to QuizForge AI** entry gate + **Faculty Portal** Create Quiz sidebar (`Dr. Ananya Rao`) | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Database Tables | `screenshots/02_database_tables_created.png` | Faculty **Database & Validation Lab** status cards, 5-table counts, Schema Overview & Live Preview | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Generated Quiz | `screenshots/03_quiz_generated.png` | Published quiz metadata pills (`MOCK MODE`, `Pydantic v2 Validated ✓`, join code `QF-xxxxx`), MCQ cards | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Schema Validated | `screenshots/04_structured_question_valid.png` | Draft/Published **Faculty answer key** ON + expanded Pydantic JSON & Validation Inspector | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Student Focus Mode | `screenshots/05_take_quiz_focus_mode.png` | **Student Portal** -> Join Code / Assessment -> Focus Mode jump chips, `answered` bar & indigo option card | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Score Dashboard | `screenshots/06_quiz_submitted_score.png` | Student **My Results** SVG Score Ring, KPI cards, Mastery Tier badge & accuracy bar | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Incorrect Only Filter | `screenshots/07_review_incorrect_only.png` | Results filtered to `Incorrect only` with missed/unanswered rationales | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Faculty Analytics | `screenshots/08_history_review.png` | Faculty **Results & Analytics** KPIs, Subject Breakdown, Incorrect Hotspots & loaded attempt review | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Input Validation Guard | `screenshots/09a_input_validation_error.png` | Inline `Invalid Quiz Parameters` alert triggered on blank Subject input with 0 DB writes | Pending manual capture (`CAPTURE_GUIDE.md`) |
| Pydantic Failure Lab | `screenshots/09b_pydantic_failure_lab.png` | Faculty Validation Lab rejecting malformed test payloads with `FAILED AS EXPECTED` table | Pending manual capture (`CAPTURE_GUIDE.md`) |

---

## 6. Prompts Used

All engineering prompts across initial requirement analysis, Pydantic/LLM/Mock design, SQLite/scoring/seeding, Obsidian Academic shell & UI repair, workspaces, and final QA review are saved verbatim in `prompt_log/` (`01`–`06`, `08`–`13`) and summarized in [PROMPT_HISTORY.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/PROMPT_HISTORY.md).

---

## 7. Testing Performed

### 7.1 Automated `pytest` + `AppTest` Suite (`116 passed` in `pytest -v`)

Full verbatim run log stored in [pytest_output.txt](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/evidence/pytest_output.txt):

| Test Module | Coverage Scope | Result |
| :--- | :--- | :--- |
| `tests/test_schemas.py` | 5–10 item bounds, `Easy`/`Medium` only, option deduplication, letter normalization, field bounds, `friendly_errors()` | **PASS** |
| `tests/test_mock_engine.py` | All 5 subjects × 2 difficulties × counts (5, 7, 10), audit of 120 curated MCQs, seeded shuffling, `Deadlocks` tag ranking, template fallback | **PASS** |
| `tests/test_llm_service.py` | Fake OpenAI client: clean JSON, code fences, single repair retry (`attempts == 2`), exhausted failure, missing key `MOCK_MODE`, auth/timeout/rate-limit/connection redaction & `caplog` audit, live connection probe tests | **PASS** |
| `tests/test_db.py` | Exact 5-table schema/PK/FK/CHECKs/indexes, `PRAGMA foreign_keys = ON`, CASCADE deletes, `save_quiz` rollback atomicity, `NULL` unanswered persistence, whitelist enforcement, seed idempotency | **PASS** |
| `tests/test_scoring.py` | 100%, partial, 0%, all-unanswered, 1-decimal rounding, Mastery/Proficient thresholds (85 / 65), empty quiz edge case, Markdown report export | **PASS** |
| `tests/test_app_smoke.py` | Role gate, empty & seeded DB rendering across Faculty & Student workspaces, blank subject guard, live LLM error -> Switch to Mock recovery, independent sidebar nav & connection states | **PASS** |
| `tests/test_generate_studio.py` | Faculty AI Generator -> review draft edits -> publish cleanly, 5 presets, Deadlocks relevance, Faculty answer key toggle, JSON export, schema inspector, Student preview handoff, XSS escaping | **PASS** |
| `tests/test_student_arena_e2e.py` | Student empty states, full Focus -> nav away/back -> Exam Sheet -> unanswered confirm -> double-submit guard -> Results -> Incorrect filter -> Retake -> cross-quiz answer isolation | **PASS** |
| `tests/test_history_lab_seed.py` | Faculty Results & Analytics filters, breakdown metrics, detailed attempt review, Markdown & CSV downloads, Lab fault scenarios, Parser Lab samples, DB previews, seed cohort distribution | **PASS** |
| `tests/test_portals_e2e.py` | Role Gate switching without losing DB/session state, cross-portal Manual Quiz Builder -> deterministic join code `QF-xxxxx` -> Student Join & Submission -> Faculty Analytics inspection, Student profile isolation, Question Bank copy & delete cascade | **PASS** |

### 7.2 Verification Scope & Remaining Manual Items

- **Verified Automatically (`116 / 116 passed`):** All unit, SQLite persistence, Pydantic contract, AI repair/redaction, `AppTest` UI smoke, and cross-portal Faculty <-> Student end-to-end flows pass deterministically against isolated temporary databases (`QUIZ_DB_PATH`).
- **Pending Live Manual/Remote Checks:** Visual browser inspection across responsive viewports (`1000px`, `1280px`, `1440px`), DevTools Console check, PNG capture under `screenshots/`, and remote live HTTP LLM generation with a paid provider `.env` key remain manual outside the offline test environment.

---

## 8. Limitations and Future Improvements

- **Simulated Roles (Single-User Local Execution):** Profile switching (`Dr. Ananya Rao` vs fictional learners) demonstrates separated UI permissions locally without cryptographic passwords, JWT sessions, or multi-tenant concurrency.
- **Unseen Custom Subject Granularity in Mock Mode:** Topics outside the 5 curated JSON banks fall back to 20 generic academic methodology templates unless a real provider API key is configured in `.env`.
- **Future Enhancements:** Password/SSO authentication, per-question timer enforcement in Student Arena, LMS QTI/Moodle XML export, and faculty CSV bulk-import.

---

## 9. Learning Outcomes

- Architected strict role separation (Faculty authoring/analytics vs Student delivery/progress) over one unified, non-breaking 5-table SQLite schema with deterministic join codes (`QF-xxxxx`) and zero schema drift.
- Eliminated Streamlit transient widget state loss and cross-learner leaks using nested `st.session_state["student_answers"][student_name][quiz_id]` callbacks and submission idempotency tokens.
- Hardened untrusted form and LLM data flows with delimited prompts, `QuizPayload` repair retries, token redaction (`redact_secret`), parameterized SQL, and HTML-escaped presentation helpers.
