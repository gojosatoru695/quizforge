# Project Report: QuizForge AI — AI-Powered Quiz Generator

> **Stack:** Python 3.12 (3.10+ compatible) · Streamlit (`1.68.0`) · SQLite (`quiz_app.db`) · Pydantic v2 (`2.14.4`) · `openai` (`3.68.0`) · `python-dotenv` (`1.2.4`) · `pytest` (`9.2.0`)

---

## 1. Problem Statement

University faculty spend substantial preparation time authoring conceptually rigorous multiple-choice assessments across introductory and intermediate computer science courses, while undergraduate students benefit from immediate, explanation-rich practice rather than delayed static answer keys. Standard LLM chat interfaces are ill-suited for reliable assessment pipelines because probabilistic text outputs frequently drift from structured schemas (producing markdown prose around JSON, invalid option labels, duplicate distractors, or wrong question counts) and cannot evaluate or persist longitudinal student performance.

**QuizForge AI** addresses these gaps with a local-first, contract-driven web application that:
1. Enforces strict **Pydantic v2** schemas and automated JSON repair/retry over any OpenAI-compatible LLM endpoint (`OpenAI`, `Google Gemini OpenAI-compat`, `Groq`, `OpenRouter`).
2. Operates seamlessly offline in a clearly badged **`MOCK_MODE`** when no API key is configured, backed by 100 curated university MCQs and an adaptive fallback generator.
3. Persists quizzes, questions, and student attempts relationally in **SQLite (`quiz_app.db`)** with `PRAGMA foreign_keys = ON`.
4. Delivers an editorial **Obsidian Academic** UI supporting both **Focus Mode** and **Exam Sheet Mode**, deterministic scoring with Mastery Tiers, an **Incorrect Only** review filter, JSON/Markdown exports, and built-in schema/database audit tools.

---

## 2. Features Implemented

| Module / Workspace | Implemented Capabilities |
| :--- | :--- |
| **Control Center Sidebar** | `QuizForge AI` branding, automatic `.env` `LLM_API_KEY` detection, Live LLM vs. Demo-Safe Mock toggle, 1-click quick-fill buttons for all 5 mandatory subjects, live SQLite telemetry counters, and idempotent **Seed Sample Data** trigger. |
| **Workspace 1: Generate Quiz (Studio)** | Input validation via `QuizRequest` (subject, topic, difficulty `Easy`/`Medium`, count `5–10`, punctuation-only guard), OpenAI-compatible + Mock generation (`generate_quiz`), immediate SQLite persistence, mode/latency/`Pydantic v2 Schema Validated ✓` pills, hidden-by-default **Faculty Answer Key** toggle, expandable **Pydantic JSON Schema & Validation Inspector**, **Launch This Quiz →** handoff, and **Export Quiz (JSON)**. |
| **Workspace 2: Take Quiz (Student Arena)** | SQLite quiz selector, student name validation, seamless mode switching between **Focus Mode (One-by-One)** (question jump matrix, Previous/Next, progress bar) and **Exam Sheet Mode (All Questions)** backed by unified `st.session_state["arena_answers"]`, blank/partial submission safeguards, immediate attempt persistence, celebratory Results Bento Dashboard (SVG accuracy ring, Mastery Tier badge, accuracy progress bar), **Incorrect Only** filter, and **Download Review Report (.md)**. |
| **Workspace 3: History & Review** | KPI Bento row (**Total Attempts**, **Average Score %**, **Best Subject**, **Quizzes Created**), clickable historical attempt cards, full per-question breakdown with chosen/correct options and explanations, **Incorrect Only** filter, and Markdown report export. |
| **Workspace 4: DB & Validation Lab** | Displays `quiz_app.db` path and row counts, read-only **SQLite Table Explorer** (`quizzes`, `questions`, `attempts` via `get_table_preview()`), and an interactive **Test Pydantic Validation Failure** runner demonstrating caught `ValidationError` diagnostics. |

---

## 3. Application Architecture / Workflow

### 3.1 Layered Architecture (Mermaid)

```mermaid
flowchart TB
    ENV[".env / Environment Variables\nLLM_API_KEY, LLM_BASE_URL, LLM_MODEL"] --> LLM["llm_service.py\nOpenAI-Compat Client + JSON Sanitizer + Retry"]
    LLM -- "Key Missing or force_mock=True" --> MOCK["mock_bank.py\n100 Curated MCQs + Dynamic Fallback"]
    LLM --> VAL["schemas.py\nQuizRequest, MCQItem, QuizPayload, Grader"]
    MOCK --> VAL
    UI["app.py\n4-Workspace Streamlit UI"] <--> VAL
    UI <--> STYLES["styles.py\nObsidian Academic CSS + HTML Components"]
    UI --> DB["db.py\nSQLite CRUD + Allowlisted Explorer"]
    SEED["seed_db.py\nIdempotent Seeder"] --> DB
    DB <--> SQLITE[("quiz_app.db\nquizzes | questions | attempts")]
```

### 3.2 End-to-End Request & Evaluation Workflow (ASCII)

```text
[Faculty Input] -> QuizRequest (Pydantic v2) -> generate_quiz()
    |--> LLM_API_KEY absent or Mock toggle ON --> mock_bank.py (MOCK_MODE)
    |--> LLM_API_KEY present --> OpenAI-compat endpoint (LIVE_LLM)
            |--> strip ```json fences & repair commas
            |--> QuizPayload.model_validate() + count check (5..10)
            |--> on failure: 1 corrective retry with exact error message
    v
save_quiz() -> SQLite (quizzes + questions) -> Preview & Schema Inspector
    |
    v  ("Launch This Quiz ->")
[Student Arena] -> Focus Mode / Exam Sheet Mode (shared arena_answers state)
    |--> Submit -> evaluate_quiz_attempt() -> score, %, Mastery Tier
    |--> save_attempt() -> SQLite (attempts.answers_json)
    v
[History & Review / DB Lab] -> Incorrect Only Filter | .md / .json Export | Live DB Tables
```

---

## 4. Database Design

All SQLite connections in [`db.py`](db.py) enforce `PRAGMA foreign_keys = ON;` and close deterministically after each transaction.

### 4.1 Entity-Relationship Diagram

```mermaid
erDiagram
    QUIZZES ||--|{ QUESTIONS : contains
    QUIZZES ||--o{ ATTEMPTS : records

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

### 4.2 Schema Specification

| Table | Columns & Constraints | Purpose |
| :--- | :--- | :--- |
| **`quizzes`** | `quiz_id INTEGER PRIMARY KEY AUTOINCREMENT`, `subject TEXT NOT NULL`, `topic TEXT NOT NULL`, `difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy', 'Medium'))`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | Stores assessment metadata for Faculty Studio and Arena selector. |
| **`questions`** | `question_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `question_text TEXT NOT NULL`, `option_a..option_d TEXT NOT NULL`, `correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D'))`, `explanation TEXT NOT NULL` | Stores normalized MCQs linked to parent quiz; indexed on `quiz_id`. |
| **`attempts`** | `attempt_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `student_name TEXT NOT NULL`, `score INTEGER NOT NULL`, `total_questions INTEGER NOT NULL`, `percentage REAL NOT NULL`, `answers_json TEXT NOT NULL`, `attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | Stores graded student attempts and per-question JSON answer snapshots; indexed on `quiz_id`. |

---

## 5. Screenshots

Place captured evaluator screenshots inside [`screenshots/`](screenshots/) using the filenames below:

1. **Workspace 1 — Faculty Quiz Studio & Pydantic Schema Inspector**  
   *Slot:* `screenshots/01_studio_generation_inspector.png`  
   *Caption:* Generated assessment preview showing `MOCK MODE` / `LIVE LLM` and `Pydantic v2 Schema Validated ✓` pills, hidden/toggled Faculty Answer Key, and expanded JSON Schema Inspector.
2. **Workspace 2 — Student Arena (Focus Mode & Exam Sheet Mode)**  
   *Slot:* `screenshots/02_arena_focus_and_sheet_mode.png`  
   *Caption:* Interactive quiz runner displaying Obsidian Academic styled radio option cards, question jump matrix, and animated completion progress bar.
3. **Workspace 2 — Score & Mastery Results Dashboard**  
   *Slot:* `screenshots/03_results_mastery_dashboard.png`  
   *Caption:* Post-submission Bento scorecard displaying SVG accuracy ring, Mastery Tier badge (`Mastery` / `Proficient` / `Needs Revision`), Correct/Incorrect/Unanswered counts, and `.md` report download.
4. **Workspace 3 — History & Review Analytics (`Incorrect Only` Filter)**  
   *Slot:* `screenshots/04_history_incorrect_filter.png`  
   *Caption:* Top KPI Bento row (`Total Attempts`, `Average Score`, `Best Subject`, `Quizzes Created`), attempt list cards, and question-by-question explanation review filtered to missed/unanswered items.
5. **Workspace 4 — Database & Validation Lab**  
   *Slot:* `screenshots/05_db_explorer_validation_lab.png`  
   *Caption:* Live read-only SQLite table preview (`quizzes`, `questions`, `attempts`) alongside caught structured errors from **Test Pydantic Validation Failure**.

---

## 6. Prompts Used

Development followed a disciplined five-stage prompt workflow documented in full (with verified artifacts and checks) in [`PROMPT_HISTORY.md`](PROMPT_HISTORY.md):

1. **Prompt 1 — Requirement Analysis & Role Definition:** Locked architecture, stack, modular layout, `.gitignore`, `.env.example`, and `.venv` environment in `ARCHITECTURE.md`.
2. **Prompt 2 — System Prompt, Pydantic Schema & Database Design:** Implemented strict Pydantic v2 models (`schemas.py`), normalized SQLite persistence (`db.py`), OpenAI-compatible JSON repair pipeline (`llm_service.py`), 100-question mock bank + dynamic generator (`mock_bank.py`), and idempotent seeder (`seed_db.py`).
3. **Prompt 3 — UI/UX System & Full Application Generation:** Built the Obsidian Academic CSS design system (`styles.py`) and 4-workspace Streamlit application (`app.py`).
4. **Prompt 4 — Automated Testing, Validation & Improvement:** Authored comprehensive `pytest` suite (`tests/test_suite.py`), fixed Focus Mode / quiz-switch / empty-DB edge cases, and completed security/secret audit.
5. **Prompt 5 — Documentation & Submission Packaging:** Produced `README.md`, `PROMPT_HISTORY.md`, `PROJECT_REPORT.md`, and `screenshots/.gitkeep`.

---

## 7. Testing Performed

### 7.1 Automated Pytest Suite (`tests/test_suite.py`)

Executed `pytest -v` in `.venv` after final code edits: **58 passed in 10.29s** (`0` failed, `0` skipped).

| Category | Test Functions | Cases | Result |
| :--- | :--- | :---: | :---: |
| **Database Integrity** | `test_db_schema_exact_tables_and_columns`, `test_db_foreign_keys_and_cascade_delete`, `test_db_table_preview_allowlist_blocks_injection` | 3 | Passed |
| **Pydantic v2 Validation** | `test_pydantic_valid_5_and_10_question_payloads` (`5`, `10`), `test_pydantic_rejects_out_of_bounds_question_count` (`0`, `4`, `11`, `15`), `test_pydantic_rejects_invalid_difficulty`, `test_pydantic_correct_option_normalization_and_rejection`, `test_pydantic_rejects_duplicate_options_case_insensitive`, `test_pydantic_rejects_blank_or_invalid_subject_and_topic` (`""`, `"   "`, `"a"`, `"---"`, `"@#$!"`), `test_pydantic_rejects_boolean_num_questions` | 15 | Passed |
| **Mock & LLM Service** | `test_mock_mode_all_5_subjects_difficulties_and_counts` (5 subjects × 2 difficulties × 3 counts), `test_mock_mode_custom_unseen_topic_generates_valid_quiz` (`5`, `7`, `10`), `test_live_llm_strips_markdown_fences_and_repairs_on_retry`, `test_live_llm_persistent_malformed_json_raises_clean_error_and_redacts_secret` | 35 | Passed |
| **Scoring, Persistence & Seeding** | `test_scoring_100_partial_and_0_percent_with_persistence` (100%, 66.7% with unanswered, 0%, Markdown export), `test_seed_database_idempotency` | 2 | Passed |
| **UI State & Security** | `test_app_empty_db_states_and_sidebar_seeding`, `test_app_focus_mode_radio_retention_and_quiz_switching`, `test_styles_html_escapes_untrusted_text` | 3 | Passed |
| **Total** | | **58** | **58 Passed** |

### 7.2 Subject & UI Verification Matrix

- **5 Mandatory Subjects × 2 Difficulties Verification:** Validated 10-question, 7-question, and 5-question generation for both `Easy` and `Medium` across `Python Basics`, `SQL Fundamentals`, `Data Structures`, `Operating Systems`, and `LLM Fundamentals` (`30` parameterized test cases + seeded DB verification).
- **Seeded Database Verification (`seed_db.py`):** Verified `10` quizzes, `55` questions, and `3` attempts (`Aarav Sharma`: `6/6` `100.0%` `Mastery`, `Meera Nair`: `5/6` `83.3%` `Proficient`, `Rohan Verma`: `3/5` `60.0%` `Needs Revision`), and verified idempotency on repeat run (`0` duplicates).
- **Live Server & CSS Verification:** Checked CSS brace balance (`69` blocks in `styles.py`), ran Streamlit `AppTest` across all 4 workspaces with zero exceptions, and probed `streamlit run app.py --server.headless true --server.port 8501` (`200 ok` on `/_stcore/health` and `200` on `/`).

---

## 8. Limitations and Future Improvements

### Current Limitations
- **Single-User Local SQLite:** SQLite (`quiz_app.db`) assumes local or single-node classroom evaluation rather than multi-tenant concurrent institutional authentication.
- **Difficulty Scope:** Intentionally constrained to `Easy` and `Medium` undergraduate levels (`5–10` MCQs per quiz) per project specification.
- **Simulated Mock Mode Synthesis:** While the 100 curated questions across the 5 core subjects are domain-authored, arbitrary unseen custom topics in `MOCK_MODE` use structural templates rather than live semantic knowledge.

### Future Improvements
- **Faculty RBAC & Campus SSO:** Add instructor/student role separation and OAuth/LMS (Canvas/Moodle LTI) grade sync.
- **Difficulty Expansion & Item Banks:** Support `Hard` / Bloom's taxonomy tagging, randomized option shuffling, and PDF/CSV syllabus ingestion for RAG-grounded question authoring.
- **Cohort Analytics:** Add per-question item difficulty statistics, misconception heatmaps, and longitudinal cohort trend charts.

---

## 9. Learning Outcomes

- **Contract-First LLM Engineering:** Learned why JSON mode alone cannot enforce domain invariants (`Literal` enums, list bounds, distinct distractors) and how combining Pydantic v2 validation with targeted error-feedback retries makes LLM pipelines reliable.
- **Stateful Streamlit Architecture:** Mastered `st.container(key=...)` CSS scoping, CommonMark HTML indentation pitfalls (`_compact_html`), and decoupling canonical `st.session_state` dictionaries (`arena_answers`) from transient widget keys (`arena_radio_*`) across mode transitions.
- **Relational Persistence & Defensive Security:** Implemented SQLite foreign-key cascades (`PRAGMA foreign_keys = ON`), allowlisted dynamic table inspection, `html.escape()` XSS protection in custom HTML cards, and secret redaction across logs and error boundaries.
- **Automated Quality Assurance:** Combined isolated `tmp_path` database fixtures, mocked OpenAI clients, and Streamlit `AppTest` flows into a fast, deterministic 58-test verification suite.
