# QuizForge AI — Enterprise Academic MCQ Studio

An AI-powered quiz generation, assessment delivery, scoring, and SQLite analytics studio designed for university faculty and undergraduate learners. Built with Python, Streamlit (`Obsidian Academic` dark design system), Pydantic v2, OpenAI-compatible LLM integration, and an offline deterministic Mock Engine backed by curated academic question banks.

---

## Key Capabilities

- **Four Focused Workspaces (`app.py` + `views/`):**
  1. **Generate (`views/studio.py`):** Create structured 5–10 question `Easy` or `Medium` MCQs via 5 quick-fill presets or any custom topic, inspect Pydantic v2 validation schemas/JSON payloads live, toggle the **Faculty answer key**, export JSON, or launch directly into the Student Arena.
  2. **Student Arena (`views/arena.py`):** Attempt saved quizzes in **Focus Mode** (one question at a time with jump chips & progress bar) or **Exam Sheet** mode without losing answers on navigation or mode switching. Includes unanswered confirmation, double-submit token guard, SVG score ring, mastery tiering (`Mastery >= 85%`, `Proficient >= 65%`, `Needs Revision < 65%`), `Incorrect only` filter, and downloadable Markdown reports.
  3. **History & Review (`views/history.py`):** Track cohort KPIs (`Total Attempts`, `Average Score %`, `Best Subject`, `Quizzes Created`), filter the `Attempts Ledger` by subject or student, inspect question-level rationales, and export attempt Markdown reports.
  4. **Database & Validation Lab (`views/lab.py`):** Audit live SQLite table row counts, foreign-key/CHECK schemas, ER relationships, allowlisted table previews, 6 adversarial Pydantic failure scenarios, and the raw LLM `extract_json` Parser Lab.
- **Resilient Live LLM + Demo-Safe Mock Mode (`llm_service.py`, `mock_bank.py`):**
  - **Live LLM Mode:** Connects to any OpenAI-compatible API (`OpenAI`, `Gemini OpenAI-compat`, `Groq`, `OpenRouter`) configured in `.env`, strips accidental Markdown fences, falls back gracefully if `response_format` is unsupported, and executes 1 automatic schema-repair retry on invalid output.
  - **Mock Mode (Default when no API key is configured):** Uses `120` curated academic MCQs (`12 Easy` + `12 Medium` each across **Python Basics**, **SQL Fundamentals**, **Data Structures**, **Operating Systems**, and **LLM Fundamentals**) with stemmed topic-relevance ranking and seeded option shuffling, plus `20` topic-parameterized fallback templates for arbitrary subjects.
- **Normalized 5-Table SQLite Database (`db.py`):** Enforces `PRAGMA foreign_keys = ON` on every connection across `quizzes`, `questions`, `attempts`, `attempt_answers`, and `generation_logs` with atomic transactions, cascading deletes, and 3 foreign-key indexes.

---

## Folder Structure

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic theme + Google Fonts
├── .env.example                  # Secret-free provider configuration template
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, quiz_app.db
├── requirements.txt              # streamlit>=1.50.0, pydantic>=2.7.0, dotenv, openai, pytest
├── app.py                        # Main Streamlit shell & single left-sidebar navigation
├── config.py                     # Env settings, dynamic QUIZ_DB_PATH, key redaction
├── schemas.py                    # Pydantic v2 contracts (QuizRequest, QuizPayload, MCQItem)
├── llm_prompts.py                # Delimited lecturer system prompt & repair prompt builders
├── llm_service.py                # OpenAI-compat client, extract_json, repair, Mock routing
├── mock_bank.py                  # Subject alias/fuzzy lookup, tag ranking, seeded option shuffle
├── scoring.py                    # Deterministic evaluation, mastery tiers, Markdown reports
├── db.py                         # 5-table SQLite schema, parameterized CRUD, allowlisted preview
├── seed_db.py                    # Idempotent seeder (10 quizzes, 60 questions, 10 attempts)
├── styles.py                     # Additive DOM-verified CSS & escaped HTML helpers
├── data/mock_bank/               # 5 curated academic JSON banks (120 MCQs total)
├── views/                        # studio.py, arena.py, history.py, lab.py
├── tests/                        # 9 pytest modules (98 tests total)
├── docs/                         # REQUIREMENT_TRACEABILITY.md & TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt
├── prompt_log/                   # Verbatim saved prompts (01–06, 08–12)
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

### 2. Environment Configuration (Optional Live LLM)
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
- **Mock Mode (Zero API Key Required):** Leave `LLM_API_KEY=` blank. QuizForge AI labels itself clearly as **MOCK MODE (Demo-Safe)** and uses curated banks + templates offline.
- **Live LLM Mode:** Set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in `.env` (examples for OpenAI, Google Gemini OpenAI-compat, Groq, and OpenRouter are commented in `.env.example`), then restart the app and enable **Live LLM Mode** under sidebar **Demo & engine controls**. Never commit `.env`.

### 3. Seed Sample Database (`quiz_app.db`)
```powershell
.\.venv\Scripts\python.exe seed_db.py
```
This idempotently populates `10` quizzes (5 subjects × Easy/Medium), `60` questions, `10` fictional student attempts, `60` answer rows, and `10` generation logs. Re-seeding clean data is available via `seed_db.py --reset` or the sidebar **Seed Sample Data** button.

### 4. Launch the Application
```powershell
.\.venv\Scripts\streamlit.exe run app.py
```
Open `http://localhost:8501` in your browser.

### 5. Run the Automated Test Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Current baseline: **98 passed** across unit, database, mocking/repair, scoring, UI `AppTest` smoke, and end-to-end tests (`QUIZ_DB_PATH` isolated per test).

---

## Screenshots & Visual Evidence

Submission screenshots belong in `screenshots/` under the exact names below. Because automated browser capture hit host user takeover (`[BROWSER_USER_TAKEOVER]`), follow the exact step-by-step instructions in [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md) to save all 10 PNGs locally:

- `screenshots/01_app_running.png` — Generate workspace with expanded sidebar
- `screenshots/02_database_tables_created.png` — Database & Validation Lab schema & counts
- `screenshots/03_quiz_generated.png` — Generated assessment metadata pills & MCQ cards
- `screenshots/04_structured_question_valid.png` — Faculty answer key + Pydantic Schema Inspector
- `screenshots/05_take_quiz_focus_mode.png` — Student Arena Focus Mode progress & selection
- `screenshots/06_quiz_submitted_score.png` — Assessment Results dashboard & Score Ring
- `screenshots/07_review_incorrect_only.png` — Results filtered to `Incorrect only`
- `screenshots/08_history_review.png` — History & Review KPIs, ledger & loaded attempt review
- `screenshots/09a_input_validation_error.png` — Inline `QuizRequest` validation error on blank input
- `screenshots/09b_pydantic_failure_lab.png` — Validation Lab schema rejection table
