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
  - **Live LLM Mode:** Connects cleanly via the official `openai` SDK to **OpenAI**, **Google Gemini (OpenAI-compat)**, **Groq**, **OpenRouter**, **NVIDIA NIM**, or any OpenAI-compatible endpoint configured in `.env`. Features `Test Connection` sidebar diagnostics, JSON mode with automatic parameter fallback, `extract_json()` code-fence isolation, 1-shot schema repair retry, and redacted error mapping.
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
├── tests/                        # 9 pytest modules (114 tests total)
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

- **Option A — Mock Mode (No API Key Required):** Leave `LLM_API_KEY` blank or unchanged. QuizForge AI stays in clearly badged **MOCK MODE** (`Live LLM not configured`) and never makes external network calls.
- **Option B — Enable Live LLM Mode (Step-by-Step Windows Guide):**
  1. **Obtain an API key** directly from your chosen provider (`OpenAI`, `Google AI Studio`, `Groq`, `OpenRouter`, or `NVIDIA Build`).
  2. **Open `.env`** in your text editor (`notepad .env` or VS Code).
  3. **Set `LLM_API_KEY`** to your personal API key (never commit `.env` to Git).
  4. **Set `LLM_BASE_URL`** to match your provider from the table below.
  5. **Set `LLM_MODEL`** to a model ID enabled on your account (and optionally `LLM_TIMEOUT_S=45`).
  6. **Save `.env`**.
  7. **Restart Streamlit** (`Ctrl+C`, then `.\.venv\Scripts\streamlit.exe run app.py` — or click **Reload .env** inside the sidebar).
  8. **Select `Live LLM`** under **Inference Engine** in the left sidebar.
  9. **Click `Test Connection`** to confirm live reachability and authentication (`LIVE LLM CONNECTED`).
  10. **Generate a real quiz** in **Generate Studio**; if a request ever fails, you can retry or click **Switch to Mock Mode and retry**.

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
| :--- | :--- | :--- |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.5-flash` |
| **Groq** | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| **NVIDIA NIM (Nemotron)** | `https://integrate.api.nvidia.com/v1` | `nvidia/llama-3.1-nemotron-70b-instruct` |

> **Cost & Quota Notice:** Live LLM calls use external provider APIs and may incur usage charges subject to your provider's billing rates and rate/token quotas. Never commit `.env` or share API keys in chat/logs.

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
Current suite: **114 passed** across config, schemas, mocking/repair, provider connection diagnostics, SQLite 5-table persistence, scoring, UI `AppTest` smoke, and end-to-end tests (`QUIZ_DB_PATH` isolated per test).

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
