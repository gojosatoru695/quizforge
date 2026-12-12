# System Architecture & Engineering Design — QuizForge AI

## 1. System Overview

**QuizForge AI** is a modular, single-user assessment platform built for university faculty and undergraduate learners. It transforms faculty topic specifications into strict, Pydantic v2–validated multiple-choice assessments via any OpenAI-compatible API or a deterministic offline Mock Mode backed by 120 curated MCQs and 20 fallback templates, persists all records inside a normalized 5-table SQLite database (`quiz_app.db`), grades attempts deterministically, and exposes four cohesive workspaces inside an **Obsidian Academic** Streamlit interface.

---

## 2. Technology Stack & Environment

| Layer | Technology | Implemented Configuration |
| :--- | :--- | :--- |
| **Runtime** | Python `3.10+` | Tested on Python `3.12.10` inside isolated `.venv` |
| **Web UI** | Streamlit `>=1.50.0,<2.0.0` | Installed `1.68.0`; wide layout, dark base theme in `.streamlit/config.toml` |
| **Validation** | Pydantic v2 (`>=2.7.0,<3.0.0`) | `QuizRequest`, `QuizPayload`, `MCQItem`, `GenerationResult`, `ScoreResult` |
| **AI Client** | `openai` SDK (`>=1.45.0`) + `python-dotenv` | OpenAI-compatible `base_url`, `response_format={"type": "json_object"}` fallback |
| **Database** | SQLite 3 (`sqlite3`) | `quiz_app.db` (overridable via `QUIZ_DB_PATH`), `PRAGMA foreign_keys = ON` |
| **Testing** | `pytest` (`>=8.0.0`) + `AppTest` | `98` automated unit, integration, smoke, and end-to-end tests |

---

## 3. Modular Repository Architecture

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic theme, sidebar colors, Plus Jakarta Sans & JetBrains Mono
├── .env.example                  # Secret-free provider presets (OpenAI, Gemini OpenAI-compat, Groq, OpenRouter)
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, .pytest_cache/, quiz_app.db
├── app.py                        # Thin shell: page config, DB init, CSS injection, single left-sidebar nav
├── config.py                     # .env loader, dynamic call-time env lookup, placeholder rejection, key redaction
├── schemas.py                    # Pydantic v2 input & MCQ output contracts + friendly_errors() formatter
├── llm_prompts.py                # Delimited SYSTEM_PROMPT, build_user_prompt(), build_repair_prompt()
├── llm_service.py                # Live LLM orchestration, extract_json(), 1-shot repair, Mock Mode switch
├── mock_bank.py                  # Subject resolver (exact/alias/difflib), tag ranking, option shuffle, templates
├── scoring.py                    # Pure deterministic grading (evaluate, mastery tiers, Markdown report export)
├── db.py                         # 5-table SQLite schema, FK cascade CRUD, parameterized SQL, allowlisted previews
├── seed_db.py                    # Idempotent CLI & UI seeder (10 quizzes, 60 questions, 10 fictional attempts)
├── styles.py                     # 111-line DOM-verified additive CSS + HTML-escaped UI rendering components
├── data/mock_bank/               # 5 JSON banks (12 Easy + 12 Medium per subject = 120 curated MCQs)
├── views/                        # Workspace UI modules decoupled from business logic
│   ├── __init__.py
│   ├── studio.py                 # Workspace 1: Generate / Faculty Quiz Studio
│   ├── arena.py                  # Workspace 2: Student Arena & Results Breakdown
│   ├── history.py                # Workspace 3: History & Review Analytics
│   └── lab.py                    # Workspace 4: Database & Validation Lab
├── tests/                        # 9 modular pytest suites + shared QUIZ_DB_PATH fixtures (98 tests)
├── docs/                         # REQUIREMENT_TRACEABILITY.md & TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt, dev/
├── prompt_log/                   # Verbatim prompt history (01–06, 08–12)
└── screenshots/                  # CAPTURE_GUIDE.md + destination for 10 submission PNGs
```

---

## 4. End-to-End Architecture & Data Flow

```mermaid
flowchart TD
    UI_G["views/studio.py<br/>Faculty Quiz Inputs"] --> VAL_IN["schemas.py<br/>QuizRequest Validation"]
    VAL_IN -->|Invalid Input| ERR_UI["Inline Field Error Alert<br/>(No API/DB call)"]
    VAL_IN -->|Valid Request| SVC["llm_service.py<br/>generate_quiz(req, force_mock)"]

    SVC -->|"force_mock or missing/placeholder key"| MOCK["mock_bank.py<br/>Subject Match + Tag Rank + Shuffle<br/>or Template Fallback"]
    SVC -->|"Live Key Present"| LLM_API["OpenAI-Compat Endpoint<br/>(json_object w/ fallback)"]

    LLM_API --> EXT["extract_json()<br/>Strip fences & isolate {...}"]
    EXT --> VAL_OUT["schemas.py<br/>QuizPayload.model_validate()"]
    VAL_OUT -->|Validation/Syntax Error on Attempt 1| REPAIR["llm_prompts.py<br/>build_repair_prompt() (1 Retry)"]
    REPAIR --> LLM_API
    VAL_OUT -->|Fails Retry 2 or Transport Error| FAIL_LLM["QuizGenerationError<br/>(Redacted + Switch to Mock CTA)"]

    MOCK --> RES["GenerationResult<br/>(payload + mode + meta)"]
    VAL_OUT -->|Valid| RES
    RES --> DB_SAVE["db.py::save_quiz()<br/>Atomic Transaction (quizzes + questions + generation_logs)"]
    DB_SAVE --> LAUNCH["views/studio.py<br/>Preview Cards / Schema Inspector / Export JSON / Launch"]

    LAUNCH --> ARENA["views/arena.py<br/>Student Arena (Focus Mode / Exam Sheet)<br/>st.session_state['answers'][quiz_id]"]
    ARENA -->|"Submit (Confirm if unanswered + token guard)"| DB_ATT["db.py::save_attempt()<br/>calls scoring.evaluate()"]
    DB_ATT --> SCORING["scoring.py<br/>score, %, tier (Mastery/Proficient/Needs Revision)"]
    SCORING --> DB_WRITE["Atomic SQLite Write<br/>(attempts + attempt_answers w/ NULL unanswered)"]
    DB_WRITE --> HIST["views/history.py & views/lab.py<br/>KPIs, Attempt Review, Schema & Validation Lab"]
```

---

## 5. Five-Table SQLite Database Schema (`quiz_app.db`)

Every SQLite connection in `db.get_conn()` sets `sqlite3.Row`, executes `PRAGMA foreign_keys = ON;`, wraps writes in explicit commit/rollback transactions, and closes cleanly. Foreign-key indexes exist on `questions(quiz_id)`, `attempts(quiz_id)`, and `attempt_answers(attempt_id)`.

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

---

## 6. Design System ("Obsidian Academic") & UI Architecture

1. **Theme Configuration (`.streamlit/config.toml`):** Dark base (`#0B0F19` canvas, `#111827` cards, `#0E1322` sidebar, `#6366F1` primary indigo, `#E5E7EB` foreground) and Google Fonts (`Plus Jakarta Sans` + `JetBrains Mono`) via native Streamlit theming (`>=1.50`).
2. **Additive CSS (`styles.py`):** 111 lines targeting only DOM-verified `data-testid` hooks in Streamlit `1.68.0` (radial top indigo glow, `stVerticalBlock` bordered bento cards, gradient primary CTA buttons, outlined secondary/download buttons, vertical `stRadioOption` cards, keyboard focus rings, `prefers-reduced-motion`).
3. **Navigation & State Discipline:** Single left sidebar navigation (`WORKSPACE_ITEMS` in `app.py`) using `st.session_state["workspace"]` callbacks (no duplicate top nav bar, no `st.tabs` for workspaces). Student answers live in `st.session_state["answers"][quiz_id][question_id]` so Focus Mode pagination, Exam Sheet switching, and cross-workspace navigation preserve answers without leaking across quiz IDs.

---

## 7. Error-Handling Matrix

| Failure Scenario | Detection Layer | User-Facing Feedback | Backend / Safety Behavior |
| :--- | :--- | :--- | :--- |
| Blank, symbol-only, oversized, or control-char Subject/Topic | `schemas.py::QuizRequest` | Inline `"Invalid Quiz Parameters"` error (`friendly_errors()`) | Rejected before LLM/Mock invocation or SQLite write |
| Missing or placeholder `LLM_API_KEY` | `config.has_live_llm()` | Live toggle disabled cleanly; persistent `MOCK MODE (Demo-Safe)` pill & `.env` setup hint | Routes deterministically to `mock_bank.generate_mock_quiz` |
| API 401 Auth / Timeout / Rate Limit / Connection Error | `llm_service._map_api_exception()` | Clean error alert + `"Switch to Mock Mode and retry"` button | `config.redact_secret()` strips tokens (`sk-`, `AIza`, `gsk_`, Bearer) from detail |
| Endpoint rejects `response_format={"type":"json_object"}` | `llm_service._request_completion()` | Transparent to faculty on retry | Automatically retries completion call once without `response_format` |
| Malformed JSON, code fences, wrong count, or Pydantic failure | `extract_json()` + `QuizPayload` | Transparently repaired if fixed on retry 2; else clean `QuizGenerationError` + Mock switch button | Runs at most 1 corrective repair call via `build_repair_prompt()` |
| Mid-transaction SQLite error | `db.get_conn()` context manager | Friendly `"Database Persistence Failed"` / `"Submission Error"` alert | Full SQLite rollback leaves 0 partial quiz/question/attempt rows |
| Unknown table preview request | `db.get_table_preview()` | Raises `ValueError` caught by Workspace 4 alert | Strictly rejects any table outside `_ALLOWED_TABLE_SET` |
| Empty SQLite database or empty filter | `views/arena.py`, `views/history.py` | Designed onboarding callouts with working `"Go to Generate"` / `"Load sample data"` buttons | Zero crashes or fabricated stats |

---

## 8. Security & Scope Assumptions

- **Single-User Local Assessment Scope:** Designed for single-instructor/classroom demo use without multi-user login; all seeded learners (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`) are fictional.
- **Untrusted Inputs & Outputs:** Faculty form inputs (`<subject_data>`, `<topic_data>`), student names, and LLM responses are treated as untrusted text: prompt delimiters strip `<`/`>`, Pydantic enforces bounds, SQL uses `?` bindings, and all dynamic UI strings pass through `html.escape()` before single-call `st.markdown(..., unsafe_allow_html=True)`.
- **Secret Hygiene:** Keys stay strictly in `.env` (gitignored); `.env.example` contains placeholders only; zero `eval`/`exec`/JS injection exists anywhere in application code.
