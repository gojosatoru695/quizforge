# QuizForge AI — Obsidian Academic Quiz Generator

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.38%2B-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-quiz__app.db-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Pydantic v2](https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![OpenAI Compatible](https://img.shields.io/badge/LLM-OpenAI--Compatible-6366F1?style=flat-square)
![Pytest](https://img.shields.io/badge/Pytest-58%20Passed-10B981?style=flat-square&logo=pytest&logoColor=white)

An enterprise-grade, local-first **AI-Powered Quiz Generator** built for university faculty and undergraduate students using **Python 3.10+**, **Streamlit**, **Pydantic v2**, **SQLite (`quiz_app.db`)**, and the **OpenAI-compatible SDK**. Designed around the custom **Obsidian Academic** dark interface (`Plus Jakarta Sans` + `JetBrains Mono`), it pairs strict schema-validated MCQ synthesis with a dual-mode student assessment runner and full SQLite inspectability.

---

## Key Features

- **Obsidian Academic Editorial UI:** Custom dark theme (`#0B0F19` canvas, `#111827` Bento cards, Electric Indigo / Mint Emerald / Amber / Rose semantic accents), interactive radio option cards, SVG score rings, and animated progress bars.
- **Faculty Generation Studio:** Generate 5–10 conceptual MCQs (`Easy` or `Medium`) for any subject/topic with strict input validation (`QuizRequest`), optional **Faculty Answer Key** reveal toggle, and one-click **Launch This Quiz →** transition into the student arena.
- **Pydantic v2 Schema Inspector:** Expandable audit drawer showing validation status, inference engine (`LIVE_LLM` / `MOCK_MODE`), latency (`ms`), and exact validated JSON output (`QuizPayload` / `MCQItem`).
- **Dual-Mode Student Arena:** Switch seamlessly mid-quiz between **Focus Mode (One-by-One)** (with question jump pills, Previous/Next controls, and live progress bar) and **Exam Sheet Mode (All Questions)** with lossless state retention in `st.session_state`.
- **Deterministic Scoring & Mastery Tiers:** Computes raw score, percentage, correct/incorrect/unanswered counts, mastery tier (`Mastery >= 85%`, `Proficient >= 65%`, `Needs Revision < 65%`), and generates downloadable **Markdown review reports (`.md`)** and **JSON quiz exports (`.json`)**.
- **History, Analytics & Incorrect-Only Filter:** Persists every quiz and student attempt in SQLite, summarizes KPIs (`Total Attempts`, `Average Score`, `Best Subject`, `Quizzes Created`), and filters question breakdowns to missed/unanswered items via **Incorrect Only**.
- **Database & Validation Lab:** Built-in read-only SQLite explorer (`quizzes`, `questions`, `attempts`) plus an interactive **Test Pydantic Validation Failure** runner for instant QA verification.

---

## Live LLM Mode vs. Mock Mode

The backend ([`llm_service.py`](llm_service.py)) adapts automatically to your environment configuration so evaluators can test every workflow immediately—with or without an API key:

| Mode | Trigger Condition | Behavior |
| :--- | :--- | :--- |
| **`LIVE_LLM`** | `LLM_API_KEY` is set in `.env` (and Demo-Safe override is off) | Calls the configured OpenAI-compatible Chat Completions endpoint (`LLM_BASE_URL` + `LLM_MODEL`), strips accidental markdown fences, validates output against `QuizPayload`, and performs one corrective LLM retry on schema/JSON errors. Supports **OpenAI**, **Google Gemini (OpenAI-compat)**, **Groq**, and **OpenRouter**. |
| **`MOCK_MODE`** | `LLM_API_KEY` is empty/unset **or** the sidebar **Mock Mode (Demo-Safe)** toggle is enabled | Runs 100% offline using [`mock_bank.py`](mock_bank.py): **100 curated MCQs** (`10 Easy` + `10 Medium` each for `Python Basics`, `SQL Fundamentals`, `Data Structures`, `Operating Systems`, and `LLM Fundamentals`) plus an adaptive dynamic fallback generator for any custom subject/topic. Clearly badged `MOCK MODE` in the UI. |

---

## Folder Structure

```text
ai-quiz-generator/
├── app.py                   # 4-workspace Streamlit application & session state machine
├── styles.py                # Obsidian Academic CSS theme, Google Fonts & sanitized HTML builders
├── schemas.py               # Pydantic v2 contracts (QuizRequest, MCQItem, QuizPayload) & grader
├── db.py                    # SQLite persistence layer (PRAGMA foreign_keys = ON) & DB explorer
├── llm_service.py           # OpenAI-compatible client, SYSTEM_PROMPT, JSON sanitizer & retry
├── mock_bank.py             # 100 curated university MCQs (5 subjects x 2 tiers x 10) + fallback
├── seed_db.py               # Idempotent SQLite initializer & sample quiz/attempt seeder
├── requirements.txt         # Runtime and pytest dependencies
├── .env.example             # Environment variable template (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)
├── .gitignore               # Ignores .env, venv/, .venv/, __pycache__/, *.pyc, .pytest_cache/, *.db
├── ARCHITECTURE.md          # Detailed system architecture, data flows & security rules
├── PROMPT_HISTORY.md        # Log of the 5 structured engineering prompts & outcomes
├── PROJECT_REPORT.md        # Academic submission report covering all 9 required sections
├── screenshots/
│   └── .gitkeep             # Directory reserved for evaluator UI screenshots
└── tests/
    └── test_suite.py        # Pytest suite (58 unit, persistence, mock/LLM & AppTest UI checks)
```

---

## Local Setup & Execution

### 1. Clone and Enter Project Directory
```bash
git clone <your-repository-url>
cd ai-quiz-generator
```

### 2. Create & Activate Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables (Optional for Mock Mode)
Copy `.env.example` to `.env`:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**
```bash
cp .env.example .env
```

Leave `LLM_API_KEY=` empty to run in **Mock Mode**, or populate `.env` for **Live LLM Mode** using any OpenAI-compatible provider:
```env
LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```
*(Preset base URLs for Google Gemini OpenAI-compat, Groq, and OpenRouter are documented inside `.env.example`.)*

### 5. Initialize & Seed Sample Data
```bash
python seed_db.py
```
Expected initial output: `10` deterministic sample quizzes across all 5 subjects (`Easy` and `Medium`), `60` curated questions, and `10` sample student attempts using fictional learner names (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, and `Kabir Singh`) spanning high scores, medium scores, below-50% scores, and unanswered questions. Re-running `python seed_db.py` is idempotent (`python seed_db.py --reset` explicitly drops and recreates tables only when requested).

### 6. Launch the Streamlit Application
```bash
streamlit run app.py
```

### 7. Run Automated Test Suite
```bash
pytest -v
```

---

## Database Schema Summary (`quiz_app.db`)

SQLite enforces `PRAGMA foreign_keys = ON` across three normalized tables:

1. **`quizzes`**: `quiz_id` (PK), `subject`, `topic`, `difficulty` (`'Easy' | 'Medium'`), `created_at`
2. **`questions`**: `question_id` (PK), `quiz_id` (FK → `quizzes.quiz_id` `ON DELETE CASCADE`), `question_text`, `option_a`, `option_b`, `option_c`, `option_d`, `correct_option` (`'A' | 'B' | 'C' | 'D'`), `explanation`
3. **`attempts`**: `attempt_id` (PK), `quiz_id` (FK → `quizzes.quiz_id` `ON DELETE CASCADE`), `student_name`, `score`, `total_questions`, `percentage`, `answers_json`, `attempted_at`

---

## Screenshots (`screenshots/`)

Capture and store the following 5 visual verification screenshots inside `screenshots/`:

1. `screenshots/01_studio_generation_inspector.png` — **Workspace 1 (Generate Quiz Studio):** Generated quiz preview, Mode/Pydantic status pills, Faculty Answer Key toggle, and expanded Pydantic JSON Schema Inspector.
2. `screenshots/02_arena_focus_and_sheet_mode.png` — **Workspace 2 (Take Quiz Arena):** Interactive Focus Mode / Exam Sheet Mode runner showing styled radio option cards, question jump matrix, and live progress bar.
3. `screenshots/03_results_mastery_dashboard.png` — **Workspace 2 (Results Dashboard):** SVG accuracy ring, Mastery Tier badge, Correct/Incorrect/Unanswered KPI cards, and `.md` report download action.
4. `screenshots/04_history_incorrect_filter.png` — **Workspace 3 (History & Review):** Top Analytics KPI Bento row, past attempt cards, and question-by-question breakdown with the **Incorrect Only** filter active.
5. `screenshots/05_db_explorer_validation_lab.png` — **Workspace 4 (DB & Validation Lab):** Live SQLite table preview (`quizzes`, `questions`, `attempts`) and caught `ValidationError` output from **Test Pydantic Validation Failure**.
