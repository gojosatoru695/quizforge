# System Architecture & Engineering Design — QuizForge AI

## 1. System Overview

**QuizForge AI** is a dual-portal university assessment platform separating educator authoring/analytics from student quiz-taking while sharing one normalized 5-table SQLite database (`quiz_app.db`). Built strictly on Python `3.10+`, Streamlit (`Obsidian Academic`), Pydantic v2, `python-dotenv`, and the `openai` SDK, it supports both provider-independent Live LLM quiz generation and deterministic offline Mock Mode alongside a full Manual Quiz Builder, join codes (`QF-xxxxx`), student-isolated assessment state, and Faculty analytics/database inspection.

---

## 2. Technology Stack & Environment

| Layer | Technology | Implemented Configuration |
| :--- | :--- | :--- |
| **Runtime** | Python `3.10+` | Verified on Python `3.12.10` inside `.venv` |
| **Web UI** | Streamlit `>=1.50.0,<2.0.0` | Installed `1.68.0`; dark base theme + Google Fonts in `.streamlit/config.toml` |
| **Validation** | Pydantic v2 (`>=2.7.0,<3.0.0`) | `QuizRequest`, `QuizPayload`, `MCQItem`, `GenerationResult`, `ScoreResult` |
| **AI Client** | `openai` SDK (`>=1.45.0`) + `python-dotenv` | OpenAI-compatible `base_url`, `response_format` fallback, `test_llm_connection()` |
| **Database** | SQLite 3 (`sqlite3`) | `quiz_app.db` (overridable via `QUIZ_DB_PATH`), `PRAGMA foreign_keys = ON` |
| **Testing** | `pytest` (`>=8.0.0`) + `AppTest` | `116` automated tests across `10` modular test files (`QUIZ_DB_PATH` isolated) |

---

## 3. Modular Repository Architecture

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic palette, sidebar surface & Google Fonts
├── .env.example                  # Secret-free provider presets (OpenAI, Gemini, Groq, OpenRouter, NIM)
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, .pytest_cache/, quiz_app.db
├── app.py                        # Entry router: page config, DB init, CSS, Role Gate / Portal routing
├── config.py                     # .env root loader, QUIZ_DB_PATH lookup, placeholder check, redaction
├── schemas.py                    # Pydantic v2 input & MCQ output contracts + friendly_errors()
├── llm_prompts.py                # Delimited lecturer SYSTEM_PROMPT, build_user_prompt(), build_repair_prompt()
├── llm_service.py                # OpenAI-compat client, extract_json(), 1-shot repair, test_llm_connection()
├── mock_bank.py                  # Subject resolver (exact/alias/difflib), tag ranking, option shuffle, templates
├── scoring.py                    # Pure deterministic grading, mastery tiers, Markdown & CSV report builders
├── db.py                         # 5-table schema, deterministic QF-xxxxx join codes, analytics & student queries
├── seed_db.py                    # Idempotent CLI & UI seeder (10 quizzes, 60 questions, 10 fictional attempts)
├── styles.py                     # 125-line DOM-verified additive CSS + escaped HTML UI & portal card helpers
├── data/mock_bank/               # 5 JSON banks (12 Easy + 12 Medium per subject = 120 curated MCQs)
├── views/
│   ├── role_gate.py              # Opening Role Selection screen (Faculty Portal / Student Portal)
│   ├── faculty_portal.py         # Faculty 7-workspace sidebar, Dr. Ananya Rao profile, Live/Mock engine UI
│   ├── faculty_builder.py        # Faculty Create Quiz: AI Generator draft studio + Manual Quiz Builder
│   ├── faculty_catalog.py        # Faculty Overview, Question Bank (copy-to-draft), My Quizzes, Assignments
│   ├── student_portal.py         # Student 6-workspace sidebar, demo student switcher, Home/Discover/Progress
│   ├── arena.py                  # Student- & quiz-isolated quiz runner (Focus/Exam), confirmation, results
│   ├── history.py                # Faculty Results & Analytics (4 filters, breakdowns, hotspots, exports)
│   ├── lab.py                    # Faculty-only Database & Validation Lab (5 tables, ER chart, fault/parser lab)
│   └── studio.py                 # Legacy compatibility alias delegating cleanly to faculty_builder.render
├── tests/                        # 10 pytest modules + temporary SQLite fixtures (116 tests total)
├── docs/                         # REQUIREMENT_TRACEABILITY.md & TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt
├── prompt_log/                   # Verbatim saved prompts (01–06, 08–13)
└── screenshots/                  # CAPTURE_GUIDE.md + destination directory for submission PNGs
```

---

## 4. Dual-Portal Workflow & Data Flow

```mermaid
flowchart TD
    ENTRY["app.py Entry Router<br/>active_role: None | faculty | student"] --> GATE["views/role_gate.py<br/>Welcome to QuizForge AI"]
    GATE -->|Enter Faculty Workspace| FAC_NAV["views/faculty_portal.py<br/>7 Independent Faculty Sections"]
    GATE -->|Enter Student Workspace| STU_NAV["views/student_portal.py<br/>6 Independent Student Sections"]

    FAC_NAV --> BUILD["views/faculty_builder.py<br/>AI Draft Generator / Manual Quiz Builder"]
    BUILD --> VAL_IN["schemas.py::QuizRequest & QuizPayload"]
    VAL_IN -->|AI Path| LLM_OR_MOCK["llm_service.py -> Live LLM or Mock Bank"]
    LLM_OR_MOCK --> VAL_IN
    VAL_IN -->|Publish Quiz| DB_SAVE["db.py::save_quiz()<br/>(quizzes + questions + generation_logs)"]
    DB_SAVE --> CODE["Deterministic Code: db.format_quiz_code(id) -> QF-xxxxx"]

    FAC_NAV --> CAT["views/faculty_catalog.py<br/>Overview / Question Bank / My Quizzes / Assignments"]
    FAC_NAV --> LAB["views/lab.py<br/>Database & Pydantic Validation Lab"]
    FAC_NAV --> ANALYTICS["views/history.py<br/>Results & Analytics + Hotspots + CSV/MD"]

    STU_NAV --> DISC["Discover Quizzes / Join Code (QF-xxxxx)"]
    CODE --> DISC
    DISC --> INSTR["Assessment Instructions (Zero Answer Leaks)"]
    INSTR --> RUNNER["views/arena.py<br/>Focus Mode / Exam Sheet<br/>st.session_state['student_answers'][student][quiz_id]"]
    RUNNER -->|Confirm unanswered + double-submit token| SCORE["db.py::save_attempt() -> scoring.py::evaluate()"]
    SCORE --> DB[(SQLite: quiz_app.db)]
    DB --> STU_RES["Student Results / Private Attempt History / My Progress"]
    DB --> ANALYTICS
```

---

## 5. Five-Table SQLite Database Schema (`quiz_app.db`)

Every SQLite connection in `db.get_conn()` sets `sqlite3.Row`, runs `PRAGMA foreign_keys = ON;`, commits or rolls back transactions atomically, and closes cleanly. Foreign-key indexes exist on `questions(quiz_id)`, `attempts(quiz_id)`, and `attempt_answers(attempt_id)`. Optional quiz descriptions (for example authored in the Manual Builder) are stored cleanly inside `generation_logs.raw_json` so mandatory DDL and `CHECK` constraints remain unaltered.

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

## 6. Design System ("Obsidian Academic") & State Isolation

1. **Theme & Additive CSS:** `.streamlit/config.toml` sets the Obsidian Academic dark colors (`#0B0F19`, `#111827`, `#0E1322`, `#6366F1`, `#E5E7EB`) and Google Fonts (`Plus Jakarta Sans` + `JetBrains Mono`). `styles.py` adds 125 lines of CSS verified against Streamlit `1.68.0` DOM hooks plus HTML-escaped portal cards, bento KPI cards, status pills, SVG score ring, and option cards.
2. **Independent Portals & Callbacks:** Faculty (`faculty_portal.py`) and Student (`student_portal.py`) maintain completely isolated sidebar navigations, headers, and footers (`Dr. Ananya Rao` vs selectable demo learners). Navigation mutates `st.session_state["active_workspace"]` only via `on_click` callbacks.
3. **Per-Student, Per-Quiz Answer Isolation:** `views/arena.py` persists learner selections in `st.session_state["student_answers"][student_name][quiz_id][question_id]`. Switching Focus Mode vs Exam Sheet, navigating questions, switching students, or switching quizzes preserves active work without leaking selections across students or quiz IDs.

---

## 7. Error-Handling Matrix

| Failure Scenario | Detection Layer | User-Facing Feedback | Backend / Safety Behavior |
| :--- | :--- | :--- | :--- |
| Blank, symbol-only, oversized, or control-char Subject/Topic | `schemas.py::QuizRequest` | Inline `"Invalid Quiz Parameters"` error (`friendly_errors()`) | Rejected before LLM/Mock invocation or SQLite write |
| Manual draft incomplete or invalid item | `views/faculty_builder.py` + `schemas.MCQItem` | Per-field inline validation banner preventing publish | No SQLite insert until all 5–10 items validate cleanly |
| Missing or placeholder `LLM_API_KEY` | `config.has_live_llm()` | Live toggle disabled cleanly; persistent `MOCK MODE` pill & `.env` setup hint | Routes deterministically to `mock_bank.generate_mock_quiz` |
| API 401 Auth / Timeout / Rate Limit / Connection Error | `llm_service._map_api_exception()` | Clean redacted alert + `"Switch to Mock Mode and retry"` CTA | `config.redact_secret()` scrubs tokens (`sk-`, `AIza`, `gsk_`, Bearer) |
| Malformed JSON, code fences, wrong count, or Pydantic failure | `extract_json()` + `QuizPayload` | Transparently repaired if fixed on retry 2; else `QuizGenerationError` | Runs at most 1 repair call via `build_repair_prompt()` |
| Invalid student join code (`QF-99999` / bad format) | `db.parse_quiz_code()` + `get_quiz_with_questions()` | Clear `"Assessment not found"` inline alert | Zero crashes or leaked records |
| Unknown table preview request | `db.get_table_preview()` | Raises `ValueError` handled cleanly in Faculty DB Lab | Strictly rejects any table outside `_ALLOWED_TABLE_SET` |
| Empty SQLite database or zero student attempts | Student Home/Arena/History & Faculty Views | Authentic empty states with clear actionable next steps | Zero fabricated metrics |

---

## 8. Security & Scope Boundaries

- **Simulated Profile Switching (No Auth Pretense):** Both `Faculty Portal` (`Dr. Ananya Rao`) and `Student Portal` (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`) are transparently badged `Demonstration Mode — Simulated Profiles`. All learners are fictional.
- **Role-Appropriate Surface Separation:** Students cannot access AI generator settings, `.env` status controls, Question Bank rationales before answering, peer students' grades, raw SQLite tables, or Pydantic schema tools; those live exclusively in Faculty workspaces.
- **Untrusted Inputs & Outputs:** Prompt inputs (`<subject_data>`, `<topic_data>`), student names, and LLM responses are sanitized: prompt delimiters strip `<`/`>`, Pydantic enforces bounds, SQL uses parameterized bindings, and dynamic HTML runs through `html.escape()` / `_format_rich_text()`.
