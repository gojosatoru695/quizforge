# AI-Powered Quiz Generator — System Architecture & Requirement Analysis

> **Target Stack:** Python 3.10+ (Verified on 3.12) · Streamlit · SQLite (`quiz_app.db`) · Pydantic v2 · `python-dotenv` · `openai` (OpenAI-Compatible SDK)
> **Design Philosophy:** Obsidian Academic — high-contrast editorial dark aesthetic, strict schema enforcement, deterministic evaluation, and transparent data inspectability.

---

## 1. Executive Summary & Architectural Goals

The **AI-Powered Quiz Generator** is a local-first, enterprise-grade assessment platform designed for two primary academic personas:

1. **University Faculty / Instructors:** Generate syllabus-aligned multiple-choice quizzes on any subject and topic (`Easy` or `Medium`, `5–10` questions), inspect strict Pydantic v2 JSON payloads in real time, curate/save quizzes to SQLite, and export clean Markdown or JSON assessments.
2. **Undergraduate Students:** Take persisted or newly generated quizzes in either **Focus Mode** (one question at a time with live progress tracking) or **Exam Sheet Mode** (full scrollable exam layout), receive immediate deterministic grading with a mastery badge and accuracy breakdown, review question-by-question explanations with an **Incorrect Only** filter, and export study reports.

### Core Architectural Principles
- **Contract-First AI Generation:** Every LLM output (and mock fallback output) must pass strict Pydantic v2 validation (`QuizPayload` / `MCQItem`) before entering UI state or database storage.
- **Provider-Agnostic OpenAI Compatibility:** Uses the official `openai` SDK configured via `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` so OpenAI, Google Gemini (OpenAI-compat), Groq, and OpenRouter work interchangeably with zero code changes.
- **Zero-Key Resilience (`MOCK_MODE`):** When `LLM_API_KEY` is missing—or when `force_mock=True`—the application enters a clearly badged `MOCK_MODE` served by `mock_bank.py`, guaranteeing full end-to-end usability without external network dependencies.
- **Transparent Auditability:** Built-in **Pydantic Schema Inspector** and **Database Explorer** tabs allow instructors and evaluators to verify structured payloads and live SQLite rows (`quizzes`, `questions`, `attempts`) directly inside Streamlit.

---

## 2. Requirement Analysis & Traceability Matrix

### 2.1 Functional Requirements

| ID | Feature Area | Specification & Constraints | Owning Module(s) |
| :--- | :--- | :--- | :--- |
| **FR-1** | **Generate Quiz** | Capture `subject` (non-empty string), `topic` (non-empty string), `difficulty` (`"Easy"` or `"Medium"`), and `num_questions` (`int`, `5 <= n <= 10`). Validate inputs via `QuizRequest` prior to generation. | `app.py`, `schemas.py` |
| **FR-2** | **Structured MCQ Output & Repair** | Produce strict JSON matching `QuizPayload` containing `MCQItem` entries (`question_text`, `option_a`, `option_b`, `option_c`, `option_d`, `correct_option` in `A/B/C/D`, `explanation`). Strip accidental markdown fences, repair/retry on validation failure, and run in clearly badged `MOCK_MODE` when `LLM_API_KEY` is absent. | `llm_service.py`, `mock_bank.py`, `schemas.py` |
| **FR-3** | **Take Quiz (Dual Runner)** | Support seamless switching between **Focus Mode** (single question view, Previous/Next/Jump navigation, live progress bar) and **Exam Sheet Mode** (all questions visible, top completion bar). Preserve all selected answers in unified `st.session_state` state when switching modes. | `app.py`, `styles.py` |
| **FR-4** | **Deterministic Score Calculation** | Compute `raw_score` (`correct_count / total_questions`), `percentage` (`0.0–100.0`), `correct_count`, `incorrect_count`, `unanswered_count`, `mastery_badge`, and segmented visual accuracy bar. Invariant: `correct + incorrect + unanswered == total_questions`. | `schemas.py`, `app.py`, `styles.py` |
| **FR-5** | **Save & Review Dashboard** | Persist quizzes, questions, and student attempts in SQLite (`quiz_app.db`). Provide an Attempt History & Review dashboard showing historical attempts, full scorecards, question-by-question explanations, and an **Incorrect Only** review filter (`is_correct == False`). | `db.py`, `app.py`, `seed_db.py` |
| **FR-6** | **Obsidian Academic UI** | Custom editorial dark UI via injected HTML/CSS (`Plus Jakarta Sans` + `JetBrains Mono`), Bento KPI cards, mastery pills, and styled A/B/C/D option cards. | `styles.py`, `app.py` |
| **FR-7** | **Pydantic Schema Inspector** | Expandable inspector showing validation badge (`VALIDATED · Pydantic v2`), mode (`LIVE_LLM` / `MOCK_MODE`), model used, latency, and formatted JSON output. | `app.py`, `schemas.py` |
| **FR-8** | **Database Explorer** | Dedicated tab rendering live read-only views of SQLite tables (`quizzes`, `questions`, `attempts`), row counts, and refresh controls via `get_table_preview()`. | `app.py`, `db.py` |
| **FR-9** | **Report & Quiz Export** | Download generated quizzes and graded attempt review reports as valid `.json` and formatted `.md` files via `st.download_button`. | `app.py`, `schemas.py` |

### 2.2 Mastery Badge Specification

| Percentage Range | Badge Label | Visual Tone (Obsidian Academic) |
| :--- | :--- | :--- |
| `85.0% – 100.0%` | `Mastery` | Mint Emerald (`#10B981`) |
| `65.0% – 84.9%` | `Proficient` | Electric Indigo (`#6366F1`) |
| `0.0% – 64.9%` | `Needs Revision` | Amber / Rose (`#F59E0B` / `#F43F5E`) |

---

## 3. System Architecture Diagrams

### 3.1 High-Level Component Architecture (Mermaid)

```mermaid
flowchart TB
    subgraph Env["Configuration & Secrets"]
        DOTENV[".env / Environment Variables\nLLM_API_KEY, LLM_BASE_URL, LLM_MODEL"]
    end

    subgraph UI["Presentation Layer (Streamlit + Obsidian Academic)"]
        APP["app.py\nNavigation, Session State Machine, Export"]
        STYLES["styles.py\nCSS Theme, Google Fonts, Bento Cards, Option Cards"]
        INSPECTOR["Pydantic Schema Inspector\nJSON Viewer & Validation Badge"]
        DBEXP["Database Explorer Tab\nLive SQLite Table Viewer"]
    end

    subgraph Domain["Domain & Validation Layer"]
        SCHEMAS["schemas.py\nMCQItem, QuizPayload, QuizRequest, Grader"]
    end

    subgraph AI["Generation & Resilience Layer"]
        LLM["llm_service.py\nOpenAI-Compat Client + JSON Sanitizer & Retry"]
        MOCK["mock_bank.py\n5 Mandatory Subjects (10 Easy + 10 Medium Each) + Dynamic Fallback"]
    end

    subgraph Persistence["Storage Layer"]
        DB["db.py\nSQLite Context Manager & Parameterized CRUD"]
        SQLITE[("quiz_app.db\nquizzes | questions | attempts")]
        SEED["seed_db.py\nIdempotent Sample Seeder"]
    end

    DOTENV --> LLM
    APP <--> STYLES
    APP --> INSPECTOR
    APP --> DBEXP
    APP <--> SCHEMAS
    APP --> LLM
    LLM -- "LLM_API_KEY Missing / force_mock=True" --> MOCK
    LLM -- "Live API Call + Retry" --> SCHEMAS
    MOCK --> SCHEMAS
    APP --> DB
    DBEXP --> DB
    SEED --> DB
    DB <--> SQLITE
```

### 3.2 Component Architecture (ASCII Fallback)

```text
+-----------------------------------------------------------------------------+
|                        STREAMLIT UI LAYER (app.py)                          |
|  [Generate Quiz]   [Take Quiz: Focus | Exam Sheet]   [History & Review]     |
|  [Database Explorer]   [Pydantic Schema Inspector]   [JSON / MD Exports]    |
+--------------------------+------------------------------+-------------------+
                           |                              |
                           v                              v
+----------------------------------+    +-------------------------------------+
|     STYLING SYSTEM (styles.py)   |    |    DOMAIN & GRADING (schemas.py)    |
|  Obsidian Academic Dark CSS      |    |  QuizRequest (5-10, Easy/Medium)    |
|  Plus Jakarta Sans / JetBrains   |    |  MCQItem, QuizPayload               |
|  Bento KPI & Option Cards        |    |  Grading & Export Helpers           |
+----------------------------------+    +------------------+------------------+
                                                           |
               +-------------------------------------------+
               |                                           |
               v                                           v
+----------------------------------+    +-------------------------------------+
|   AI ENGINE (llm_service.py)     |    |   PERSISTENCE LAYER (db.py)         |
|  OpenAI-Compat SDK (.env config) |    |  SQLite Connection (PRAGMA FK=ON)   |
|  Tier 1: JSON Mode API Call      |    |  quizzes / questions / attempts     |
|  Tier 2: Fence Strip & Sanitize  |    |  Allowlisted get_table_preview()    |
|  Tier 3: Corrective Retry        |    +------------------+------------------+
|  Tier 4: MOCK_MODE (mock_bank.py)|                       |
+----------------------------------+                       v
                                        +-------------------------------------+
                                        |       SQLite: quiz_app.db           |
                                        |  Seeded via seed_db.py (Idempotent) |
                                        +-------------------------------------+
```

---

## 4. Modular File Structure & Responsibility Contracts

```text
ai-quiz-generator/
├── ARCHITECTURE.md          # System blueprint, contracts, data flows, security rules
├── .env.example             # Safe template for LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
├── .gitignore               # Excludes .env, venv/, .venv/, __pycache__/, *.pyc, .pytest_cache/
├── requirements.txt         # Runtime & test dependencies
├── app.py                   # Streamlit entrypoint, tabs, state machine, UI orchestration
├── schemas.py               # Pydantic v2 models (MCQItem, QuizPayload, QuizRequest) & grader
├── llm_service.py           # OpenAI-compatible client, SYSTEM_PROMPT, JSON repair & retry pipeline
├── mock_bank.py             # 100 curated MCQs (5 subjects x 2 difficulties x 10) + dynamic fallback
├── styles.py                # Obsidian Academic CSS, fonts, Bento KPI & option card HTML renderers
├── db.py                    # SQLite DDL, transactional CRUD helpers, DB Explorer preview queries
├── seed_db.py               # Idempotent sample quizzes & student attempts initializer
└── tests/
    └── test_suite.py        # Pytest unit & integration tests (schemas, repair, grader, db, exports)
```

### Module Contracts

1. **`schemas.py`**
   - `DifficultyLevel = Literal["Easy", "Medium"]`
   - `OptionChoice = Literal["A", "B", "C", "D"]`
   - `QuizRequest(BaseModel)`: validates `subject` (stripped, non-empty), `topic` (stripped, non-empty), `difficulty`, and `num_questions` (`Field(ge=5, le=10)`).
   - `MCQItem(BaseModel)`: validates `question_text` (stripped, min 10 chars), `option_a..d` (stripped, non-empty, all 4 distinct case-insensitively), `correct_option` (lowercase inputs normalized before `Literal["A", "B", "C", "D"]` check), and `explanation` (stripped, min 15 chars).
   - `QuizPayload(BaseModel)`: `subject`, `topic`, `difficulty`, and `questions: list[MCQItem]` with a validator enforcing `5 <= len(questions) <= 10`.
   - Deterministic scoring helpers: `calculate_mastery_badge(percentage)`, `evaluate_attempt(questions, user_answers)` computing `score`, `total_questions`, `percentage`, `correct_count`, `incorrect_count`, `unanswered_count`, `mastery_badge`, and per-question review items.

2. **`llm_service.py`**
   - Loads `.env` via `python-dotenv` and reads `LLM_API_KEY`, `LLM_BASE_URL` (default `https://api.openai.com/v1`), and `LLM_MODEL` (default `gpt-4o-mini`).
   - Defines `SYSTEM_PROMPT` instructing the model to act as an undergraduate university professor emitting strict JSON matching `QuizPayload` with zero markdown fences or extra prose.
   - Exposes `generate_quiz(request: QuizRequest, force_mock: bool = False) -> tuple[QuizPayload, dict[str, Any]]` returning `(payload, metadata)` where metadata contains `mode` (`"LIVE_LLM"` or `"MOCK_MODE"`), `model_used`, `validation_status`, `raw_json`, and `latency_ms`.

3. **`mock_bank.py`**
   - Provides 10 high-quality MCQs **each** for `Easy` and `Medium` difficulty (100 curated questions total) across all 5 mandatory subjects:
     1. `Python Basics`
     2. `SQL Fundamentals`
     3. `Data Structures`
     4. `Operating Systems`
     5. `LLM Fundamentals`
   - Includes a smart dynamic fallback generator so any custom subject/topic entered by a user produces realistic, distinct, Pydantic-valid 5–10 question quizzes in `MOCK_MODE`.

4. **`db.py`**
   - Enforces `PRAGMA foreign_keys = ON` on every connection to `quiz_app.db` (configurable via `QUIZ_DB_PATH` or explicit `db_path` argument).
   - Implements clean CRUD & explorer helpers:
     - `init_db(db_path=None)`
     - `save_quiz(payload, db_path=None) -> int`
     - `get_all_quizzes(db_path=None) -> list[dict]`
     - `get_quiz_with_questions(quiz_id, db_path=None) -> dict | None`
     - `save_attempt(quiz_id, student_name, score, total_questions, percentage, answers_json, db_path=None) -> int`
     - `get_all_attempts(db_path=None) -> list[dict]`
     - `get_attempt_details(attempt_id, db_path=None) -> dict | None`
     - `get_dashboard_stats(db_path=None) -> dict`
     - `get_table_preview(table_name, limit=100, db_path=None) -> list[dict]` (strictly allowlisted to `{"quizzes", "questions", "attempts"}`)

5. **`styles.py`**
   - Injects Obsidian Academic CSS theme (`#0B0F17` canvas, `#121826` card surface, `#1E293B` elevated border, `#F8FAFC` text, `#94A3B8` secondary text, `#E5A93C` academic gold, `#6366F1` accent indigo, `#10B981` emerald, `#F43F5E` rose).
   - Loads `Plus Jakarta Sans` and `JetBrains Mono` from Google Fonts.
   - Provides `html.escape`-sanitized HTML builders for Bento KPI cards, mastery badges, stacked accuracy bars, mode pills, and question review cards.

6. **`app.py`**
   - Streamlit multi-tab entrypoint (`Generate Quiz`, `Take Quiz`, `History & Review`, `Database Explorer`), unified `st.session_state` runner supporting both Focus Mode and Exam Sheet Mode, live Pydantic Schema Inspector, Incorrect Only filter, and JSON/Markdown exports.

7. **`seed_db.py`**
   - Idempotent setup script initializing `quiz_app.db`, inserting sample quizzes across all 5 mandatory subjects for both `Easy` and `Medium` difficulty, and seeding 3 fictional student attempts (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`).

8. **`tests/test_suite.py`**
   - Offline deterministic `pytest` suite covering Pydantic v2 rules, JSON fence stripping & repair retries, `MOCK_MODE` coverage, deterministic scoring, SQLite FK cascades and CRUD, and export formats.

---

## 5. SQLite Database Schema (`quiz_app.db`)

All connections execute `PRAGMA foreign_keys = ON;`. The schema defines the exact three inspectable tables exposed in the Database Explorer: `quizzes`, `questions`, and `attempts`.

```mermaid
erDiagram
    QUIZZES ||--|{ QUESTIONS : contains
    QUIZZES ||--o{ ATTEMPTS : receives

    QUIZZES {
        INTEGER quiz_id PK
        TEXT subject
        TEXT topic
        TEXT difficulty
        TIMESTAMP created_at
    }

    QUESTIONS {
        INTEGER question_id PK
        INTEGER quiz_id FK
        TEXT question_text
        TEXT option_a
        TEXT option_b
        TEXT option_c
        TEXT option_d
        TEXT correct_option
        TEXT explanation
    }

    ATTEMPTS {
        INTEGER attempt_id PK
        INTEGER quiz_id FK
        TEXT student_name
        INTEGER score
        INTEGER total_questions
        REAL percentage
        TEXT answers_json
        TIMESTAMP attempted_at
    }
```

### 5.1 Canonical DDL

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS quizzes (
    quiz_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy', 'Medium')),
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
    percentage REAL NOT NULL,
    answers_json TEXT NOT NULL,
    attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_questions_quiz_id ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id ON attempts(quiz_id);
```

---

## 6. End-to-End Data Flows & Session State Machine

### 6.1 Quiz Generation & Repair Pipeline

```mermaid
sequenceDiagram
    actor Faculty
    participant UI as app.py (Generate Tab)
    participant Val as schemas.py (QuizRequest / QuizPayload)
    participant LLM as llm_service.py
    participant API as OpenAI-Compat Endpoint
    participant Mock as mock_bank.py
    participant DB as db.py (quiz_app.db)

    Faculty->>UI: Enter Subject, Topic, Difficulty, Count (5-10)
    UI->>Val: Validate QuizRequest
    UI->>LLM: generate_quiz(request, force_mock)

    alt LLM_API_KEY Missing OR force_mock=True
        LLM->>Mock: build_mock_quiz(request)
        Mock-->>LLM: Validated QuizPayload + raw_json
        LLM-->>UI: (QuizPayload, metadata[mode="MOCK_MODE"])
    else Live API Key Present
        LLM->>API: ChatCompletion with SYSTEM_PROMPT
        API-->>LLM: Raw response text
        LLM->>LLM: Strip markdown fences & extract JSON
        LLM->>Val: QuizPayload.model_validate(...)
        alt JSONDecodeError / ValidationError / Count Mismatch
            LLM->>API: Single Corrective Repair Retry + Error Summary
            API-->>LLM: Repaired response text
            LLM->>LLM: Strip fences & extract JSON
            LLM->>Val: Re-validate QuizPayload
        end
        LLM-->>UI: (QuizPayload, metadata[mode="LIVE_LLM"])
    end

    UI->>UI: Render Preview + Pydantic Schema Inspector
    Faculty->>UI: Save Quiz to Database
    UI->>DB: save_quiz(payload)
    DB-->>UI: quiz_id
```

### 6.2 Student Quiz Runner & Review Flow

1. **Quiz Selection / Initialization:**
   - Selecting a quiz loads `questions` ordered by `question_id ASC` into `st.session_state` and resets active answers, Focus Mode index (`0`), and submission banner state.
2. **Dual-Mode Execution:**
   - **Focus Mode:** Renders one question at a time with option cards bound to unified `user_answers[question_id]`, question index pills (`1..N`), `Previous` / `Next` buttons, and a live completion progress bar.
   - **Exam Sheet Mode:** Renders all questions sequentially bound to the identical `user_answers[question_id]` map so switching modes mid-attempt preserves every selection.
3. **Submission & Deterministic Grading:**
   - Clicking **Submit Quiz** computes `correct_count`, `incorrect_count`, `unanswered_count` (where `correct + incorrect + unanswered == total_questions`), `score = correct_count`, `percentage = round((correct_count / total_questions) * 100, 1)`, and `mastery_badge`.
4. **Persistence & Review:**
   - `save_attempt(...)` writes summary metrics and structured per-question response JSON (`answers_json`) into `attempts`.
   - **History & Review** renders Bento scorecards, accuracy bar, and question-by-question explanations with an **Incorrect Only** toggle filtering to missed/unanswered questions.

---

## 7. Error-Handling, JSON Repair & Resilience Strategy

### 7.1 Structured Output Recovery Pipeline

| Stage | Trigger | Mechanism | Outcome |
| :--- | :--- | :--- | :--- |
| **Stage 1: Constrained Prompting** | Live API call | Sends `SYSTEM_PROMPT` instructing pure JSON output + `response_format={"type": "json_object"}` (auto-retrying without `response_format` if an OpenAI-compatible provider returns HTTP 400). | Raw JSON response |
| **Stage 2: Fence Stripping & Sanitization** | Before parsing every live response | Strips ` ```json ... ``` ` / ` ``` ... ``` ` fences, isolates outermost JSON `{...}`, removes trailing commas before `}` / `]`, normalizes `correct_option` casing, and checks question count against `request.num_questions`. | Parseable dict |
| **Stage 3: Single Corrective Retry** | `JSONDecodeError`, `ValidationError`, or question count mismatch | Re-prompts the LLM once with the exact error details, requesting strictly valid JSON matching `QuizPayload` and exact question count. | Validated `QuizPayload` (`REPAIRED_ON_RETRY`) |
| **Stage 4: Explicit Error / Mock Offer** | Missing `LLM_API_KEY`, `force_mock=True`, exhausted retry, or API network/auth error | Missing key / `force_mock` activates transparent `MOCK_MODE`. Exhausted live failures raise `LLMServiceError` with sanitized diagnostics and an explicit UI option to fall back to `MOCK_MODE`. | Zero silent failures |

### 7.2 Defensive Database & UI Guards
- Foreign keys enforced on every SQLite connection (`PRAGMA foreign_keys = ON`).
- `seed_db.py` checks existing rows before seeding so repeated runs never duplicate data.
- Empty filter states (e.g., `"Incorrect Only"` on a 100% score attempt) render informative academic callouts rather than blank panels.

---

## 8. Security, Privacy & Secret Handling Rules

1. **Zero Secret Exposure (Strict Boundary):**
   - API keys reside exclusively in local `.env` or environment variables (`LLM_API_KEY`).
   - `.gitignore` strictly excludes `.env`, `venv/`, `.venv/`, `__pycache__/`, `*.pyc`, and `.pytest_cache/`.
   - `.env.example` holds only empty placeholders and public base URL templates.
   - Never log, return, persist to SQLite, show in Pydantic Schema Inspector, or export `LLM_API_KEY`. Exception strings redact common token patterns (`sk-...`, `AIza...`, `gsk_...`).
2. **SQL Injection Prevention:**
   - Every SQL statement uses parameterized `?` bindings.
   - `get_table_preview(table_name)` strictly validates `table_name` against `frozenset({"quizzes", "questions", "attempts"})` before running any table query.
3. **HTML / XSS Sanitization:**
   - All dynamic text interpolated into `styles.py` HTML templates passes through `html.escape(text)`.
4. **Input Validation & Bounds:**
   - `QuizRequest` validates `subject`, `topic`, `difficulty` (`Easy | Medium`), and `num_questions` (`5–10`) before any LLM or SQLite call.
