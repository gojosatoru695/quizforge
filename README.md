# QuizForge AI — Faculty & Student Assessment Platform

An AI-powered university quiz authoring, delivery, grading, and analytics platform built with Python, Streamlit (`Obsidian Academic` dark UI), Pydantic v2, OpenAI-compatible LLM integration, and a normalized 5-table SQLite database (`quiz_app.db`).

QuizForge AI separates educator authoring/analytics from learner assessment workflows behind a **Role Selection Entry Screen** (`Demonstration Mode — Simulated Profiles`) with instant **Switch Portal** navigation while reading and writing the same underlying SQLite records.

---

## Key Capabilities

### Role Selection Entry (`views/role_gate.py`)
- Displays **Welcome to QuizForge AI** (*"One platform for creating, delivering and understanding assessments."*) with the `Demonstration Mode — Simulated Profiles` badge.
- Routes users into two independent sidebars and session contexts: **Faculty Portal** (`Enter Faculty Workspace`) or **Student Portal** (`Enter Student Workspace`).

### Faculty Portal (`views/faculty_portal.py` — 7 Workspaces)
1. **Overview (`views/faculty_catalog.py`):** Assessment metrics (`Active Quizzes`, `Total Questions`, `Student Attempts`, `Cohort Average`), most-attempted quizzes, lowest-accuracy topics, and one-click actions to create or review quizzes.
2. **Create Quiz (`views/faculty_builder.py`):** Dual authoring workflow combining:
   - **AI Quiz Generator:** Create `5`–`10` `Easy` or `Medium` MCQs from 5 quick-fill presets (**Python Basics**, **SQL Fundamentals**, **Data Structures**, **Operating Systems**, **LLM Fundamentals**) or any custom topic, inspect Pydantic v2 schemas/JSON live, edit any generated item in a structured review draft before saving, or reset cleanly.
   - **Manual Quiz Builder:** Author custom MCQs question-by-question (`title/subject`, `topic`, optional `description`, `difficulty`) with add, edit, duplicate, move up/down reorder, delete, live student-style preview toggle, per-item Pydantic validation, and one-click publish generating deterministic join codes (`QF-00001`, `QF-00012`, …).
3. **Question Bank (`views/faculty_catalog.py`):** Browse and filter all saved SQLite questions across quizzes (by Subject, Difficulty, or keyword), reveal rationales for review, and copy items into the Draft Builder without mutating source rows.
4. **My Quizzes (`views/faculty_catalog.py`):** Inspect published quizzes, copy join codes (`QF-xxxxx`), preview questions cleanly without SQL mutations, duplicate assessments, export quiz JSON, or safely delete quizzes (with 2-step confirmation cascade).
5. **Assignments & Sessions (`views/faculty_catalog.py`):** Manage delivery metadata, join codes (`QF-xxxxx`), question counts, and observed submission counts.
6. **Results & Analytics (`views/history.py`):** Filter cohort submissions by Student, Subject, Quiz, or Difficulty; view `Subject & Quiz Breakdown` summaries, `Incorrect-Question Analysis` hotspots, complete question-by-question attempt reviews (`All questions` / `Incorrect only`), downloadable `.md` attempt reviews, and downloadable `.csv` analytics reports (`scoring.build_analytics_csv`).
7. **Database & Validation Lab (`views/lab.py`):** Faculty-only inspector showing live SQLite table row counts, foreign-key/CHECK schemas, ER DOT graph, allowlisted table previews, 6 adversarial Pydantic failure scenarios, and the raw JSON `extract_json` Parser Lab.

### Student Portal (`views/student_portal.py` + `views/arena.py` — 6 Workspaces)
1. **Home:** Personal greeting (`Aarav Sharma` default + 5 simulated learner profiles), student-only KPIs (`Quizzes Completed`, `Average Score`, `Best Score`, `Latest Score`), latest attempt card, recommended practice, and suggested revision topics.
2. **Discover Quizzes:** Search and filter published quizzes, browse subject categories, inspect metadata cleanly without revealing answers or rationales, or enter via join code.
3. **My Assessments:** Timed-free **Join Quiz** code entry (`QF-00012` or `12`), **Assessment Instructions** screen (zero answer leakage), interactive quiz runner with **Focus Mode** (one-by-one + jump chips) and **Exam Sheet** mode, nested per-student & per-quiz session answer state (`st.session_state["student_answers"][student_name][quiz_id]`) preventing leaks when switching learners/quizzes, unanswered confirmation, double-submit token guard, and immediate graded results.
4. **My Results:** Dedicated review workspace for the active learner's graded attempt with SVG score ring, mastery tier (`Mastery >= 85%`, `Proficient >= 65%`, `Needs Revision < 65%`), `Incorrect only` filter, explanations, retake reset, and `.md` download.
5. **Attempt History:** Private attempt ledger scoped strictly to the active student profile, displaying past scores and question-level remediation.
6. **My Progress:** Longitudinal subject-level accuracy averages and topic-level missed-question recommendations derived deterministically from saved `attempt_answers`.

### AI Engine & 5-Table SQLite Layer (`llm_service.py`, `mock_bank.py`, `db.py`)
- **Live LLM + Demo-Safe Mock Switching:** Official `openai` SDK supporting **OpenAI**, **Google Gemini (OpenAI-compat)**, **Groq**, **OpenRouter**, and **NVIDIA NIM** via `.env`, featuring `Test Connection`, `response_format` fallback, `extract_json()`, 1-shot schema repair, redacted errors, and deterministic **MOCK MODE** (`120` curated MCQs across 5 subjects + `20` dynamic template items).
- **Normalized 5-Table Schema:** Preserves `quizzes`, `questions`, `attempts`, `attempt_answers`, and `generation_logs` with `PRAGMA foreign_keys = ON`, CASCADE deletes, and UTC/local timestamp conversion. Optional manual descriptions store cleanly inside `generation_logs.raw_json` without altering mandatory table DDL.

---

## Folder Structure

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic theme, sidebar palette & Google Fonts
├── .env.example                  # Secret-free provider configuration template
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, .pytest_cache/, quiz_app.db
├── requirements.txt              # streamlit>=1.50.0, pydantic>=2.7.0, dotenv, openai, pytest
├── app.py                        # Thin shell & dual-portal entry router (Role Gate / Faculty / Student)
├── config.py                     # Env settings, dynamic QUIZ_DB_PATH, placeholder rejection, redaction
├── schemas.py                    # Pydantic v2 contracts (QuizRequest, QuizPayload, MCQItem)
├── llm_prompts.py                # Delimited lecturer system prompt & repair prompt builders
├── llm_service.py                # OpenAI-compat client, extract_json, repair, connection check, Mock routing
├── mock_bank.py                  # Subject alias/fuzzy lookup, tag ranking, seeded option shuffle
├── scoring.py                    # Deterministic evaluation, mastery tiers, Markdown & CSV export builders
├── db.py                         # 5-table SQLite schema, parameterized CRUD, analytics & portal queries
├── seed_db.py                    # Idempotent CLI & UI seeder (10 quizzes, 60 questions, 10 attempts)
├── styles.py                     # 125-line DOM-verified additive CSS & escaped HTML UI components
├── data/mock_bank/               # 5 curated academic JSON banks (120 MCQs total)
├── views/
│   ├── role_gate.py              # Welcome & Faculty/Student Portal selection gate
│   ├── faculty_portal.py         # Faculty 7-section sidebar, Dr. Ananya Rao profile & LLM controls
│   ├── faculty_builder.py        # AI Quiz Generator draft studio + Manual Quiz Builder
│   ├── faculty_catalog.py        # Faculty Overview, Question Bank, My Quizzes & Assignments
│   ├── student_portal.py         # Student 6-section sidebar, learner switcher, Home/Discover/Progress
│   ├── arena.py                  # Student- & quiz-isolated quiz runner (Focus/Exam) & results view
│   ├── history.py                # Faculty Results & Analytics (filters, breakdowns, hotspots, exports)
│   ├── lab.py                    # Faculty-only Database & Pydantic Validation Lab
│   └── studio.py                 # Legacy compatibility alias delegating to faculty_builder.render
├── tests/                        # 10 pytest modules covering unit, DB, mock, LLM, AppTest & E2E portals
├── docs/                         # REQUIREMENT_TRACEABILITY.md & TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt
├── prompt_log/                   # Verbatim saved prompts (01–06, 08–13)
└── screenshots/                  # CAPTURE_GUIDE.md & target directory for submission PNGs
```

---

## Setup & Execution (Windows PowerShell)

> Use separate statements or `;` in PowerShell (do not chain with `&&`).

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(macOS/Linux alternative: `python3 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`.)*

### 2. Environment Configuration (Mock Mode vs Live LLM Setup)

Copy `.env.example` to `.env` in the project root:
```powershell
Copy-Item .env.example .env
```

- **Option A — Mock Mode (No API Key Required):** Leave `LLM_API_KEY` blank or unchanged. QuizForge AI launches in clearly badged **MOCK MODE** (`Live LLM not configured`) and never makes external network calls.
- **Option B — Enable Live LLM Mode:**
  1. Obtain an API key from **OpenAI**, **Google AI Studio**, **Groq**, **OpenRouter**, or **NVIDIA Build**.
  2. Open `.env` and set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and optional `LLM_TIMEOUT_S=45`.
  3. Restart Streamlit or click **Reload .env** inside the Faculty Portal sidebar (`Engine`), switch **Inference Engine** to **Live LLM**, and click **Test Connection**.

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
| :--- | :--- | :--- |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.5-flash` |
| **Groq** | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| **NVIDIA NIM** | `https://integrate.api.nvidia.com/v1` | `nvidia/llama-3.1-nemotron-70b-instruct` |

> **Security Notice:** Never commit `.env` or share API keys in chat/logs. Keys stay in `.env` and are scrubbed by `config.redact_secret()`.

### 3. Seed Sample Database (`quiz_app.db`)
```powershell
.\.venv\Scripts\python.exe seed_db.py
```
Populates `10` quizzes (5 subjects × Easy/Medium), `60` questions, `10` fictional student attempts (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`), `60` answer rows, and `10` generation logs. Use `seed_db.py --reset` to rebuild sample records cleanly.

### 4. Launch the Application
```powershell
.\.venv\Scripts\streamlit.exe run app.py
```
Open `http://localhost:8501` in your browser, start at **Welcome to QuizForge AI**, and explore both **Faculty Portal** and **Student Portal**.

### 5. Run the Automated Test Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Current verified run: **116 passed** across `10` test modules (`tests/conftest.py` + `QUIZ_DB_PATH` temporary SQLite isolation per test).

---

## Screenshots & Visual Evidence

Submission screenshots belong in `screenshots/`. Follow the step-by-step capture instructions updated for the Dual-Portal workflow in [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md).
