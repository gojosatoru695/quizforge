# Prompt Engineering & Development History

This document records the five structured prompt stages used to architect, implement, test, and package **QuizForge AI (Obsidian Academic Quiz Generator)**.

---

## Prompt 1: Requirement Analysis & Role Definition

> **Prompt Text:**
> Act as a Principal Full-Stack AI Engineer and UI/UX Systems Architect. We are building an enterprise-grade, visually stunning "AI-Powered Quiz Generator" for university faculty and undergraduate students within a strict Python 3.10+ / Streamlit / SQLite stack. Before writing application code, perform a thorough Requirement Analysis and System Design and save it to `ARCHITECTURE.md`. Lock in the tech stack (`Python 3.10+`, `Streamlit`, `SQLite quiz_app.db`, `Pydantic v2`, `python-dotenv`, `openai` OpenAI-compatible SDK), all 5 core functional features (Quiz Generation, Structured MCQ Output with repair/retry and Mock Mode, Focus/Exam Sheet runner, Deterministic Scoring, SQLite Save & Review with Incorrect-Only filter), and innovative differentiators (Obsidian Academic dark UI, Pydantic Schema Inspector, Database Explorer, JSON/Markdown exports). Create `.gitignore`, `.env.example`, `requirements.txt`, and set up `.venv` with dependencies installed before writing UI code.

### Outcome & Engineering Verification
- Authored [ARCHITECTURE.md](ARCHITECTURE.md) containing requirements traceability (`FR-1`–`FR-9`), Mermaid and ASCII component diagrams, SQLite ER schema, data flow sequences, 4-tier JSON repair strategy, and security/secret handling rules.
- Created [.gitignore](.gitignore) strictly ignoring `.env`, `venv/`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, and `*.db`.
- Created [.env.example](.env.example) and [requirements.txt](requirements.txt), initialized `.venv` using Windows Python `3.12.10`, and verified package imports (`streamlit 1.68.0`, `pydantic 2.14.4`, `python-dotenv 1.2.4`, `openai 3.68.0`, `pytest 9.2.0`).

---

## Prompt 2: System Prompt, Pydantic Schema & Database Design

> **Prompt Text:**
> Implement the data, validation, and AI backend layers with clean, well-commented, modular code:
> 1. `schemas.py`: `MCQItem` (stripped `question_text` >= 10 chars, 4 case-insensitively distinct options, `correct_option` normalized to `A/B/C/D`, `explanation` >= 15 chars), `QuizPayload` (5–10 items, `Easy`/`Medium`), and `QuizRequest` user input validator.
> 2. `db.py`: Enforce `PRAGMA foreign_keys = ON` and create exact tables `quizzes`, `questions`, and `attempts` with cascading foreign keys plus CRUD and explorer helpers (`init_db`, `save_quiz`, `get_all_quizzes`, `get_quiz_with_questions`, `save_attempt`, `get_all_attempts`, `get_attempt_details`, `get_dashboard_stats`, `get_table_preview`).
> 3. `llm_service.py` & `mock_bank.py`: Read `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` from `.env` via `python-dotenv`; define a professor-persona `SYSTEM_PROMPT`; implement `generate_quiz(request, force_mock=False) -> tuple[QuizPayload, dict]` with markdown-fence stripping and retry-once validation repair; provide 10 Easy and 10 Medium MCQs each across `Python Basics`, `SQL Fundamentals`, `Data Structures`, `Operating Systems`, and `LLM Fundamentals` plus a dynamic fallback generator for custom topics.
> 4. `seed_db.py`: Idempotent seeder initializing `quiz_app.db`, populating Easy and Medium quizzes for all 5 subjects, and inserting 3 fictional student attempts (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`).

### Outcome & Engineering Verification
- Implemented [schemas.py](schemas.py), [db.py](db.py), [llm_service.py](llm_service.py), [mock_bank.py](mock_bank.py), and [seed_db.py](seed_db.py) with deterministic scoring (`evaluate_quiz_attempt()`) and secret redaction (`_redact_secrets()`).
- Executed `python seed_db.py` twice in sequence to verify idempotency: Run 1 inserted `10` quizzes and `3` attempts (`55` total questions); Run 2 inserted `0` duplicates.
- Verified all `100` curated mock MCQs (`5` subjects × `2` difficulties × `10` questions) and custom dynamic fallback questions pass `QuizPayload.model_validate()`.

---

## Prompt 3: UI/UX System & Full Application Generation

> **Prompt Text:**
> Build the frontend UI in `styles.py` and `app.py` with flagship EdTech SaaS polish ("Obsidian Academic"):
> 1. `styles.py`: Load `Plus Jakarta Sans` and `JetBrains Mono` Google Fonts; apply `#0B0F19` radial-glow canvas, `#111827` Bento cards with `14px` radius and `#6366F1` hover glow, Electric Indigo / Mint Emerald / Amber / Rose accents; style sidebar, tab pills, gradient CTA buttons, custom option cards, animated progress bar, and reusable HTML helpers (`render_hero`, `render_kpi_card`, `render_status_pill`, `render_question_card`, `render_review_card`).
> 2. `app.py`: Implement Control Center sidebar (Live/Mock toggle, 5 quick-fill presets, live DB counters, Seed button) and 4 full workspaces: Workspace 1 (Generate Quiz Studio + Faculty Answer Key toggle + Schema Inspector + JSON export + Launch Quiz CTA), Workspace 2 (Take Quiz Arena with Focus Mode / Exam Sheet Mode, live tracker, blank/partial guards, Mastery results dashboard + `.md` report export + Incorrect Only filter), Workspace 3 (History & Review Analytics), and Workspace 4 (Database & Validation Lab with live table previews and "Test Pydantic Validation Failure" demo).

### Outcome & Engineering Verification
- Implemented [styles.py](styles.py) with `_compact_html()` indentation stripping and `html.escape()` XSS protection across all HTML card helpers (`render_hero`, `render_kpi_card`, `render_status_pill`, `render_question_card`, `render_review_card`, `render_progress_bar`, `render_score_ring`, `render_banner`, `render_sidebar_brand`, `render_sidebar_telemetry`, `render_attempt_list_card`).
- Implemented [app.py](app.py) with `st.container(key=...)` CSS scoping, unified `st.session_state["arena_answers"]` storage across runner modes, and zero Streamlit `use_container_width` deprecation warnings.
- Verified CSS brace balance (`69` blocks), executed Streamlit `AppTest` across all 4 workspaces with zero exceptions, and probed `streamlit run app.py --server.headless true --server.port 8501` (`200 ok` on `/_stcore/health` and `200` on `/`).

---

## Prompt 4: Automated Testing, Validation & Improvement

> **Prompt Text:**
> Perform comprehensive testing, edge-case hardening, and code refinement:
> 1. Create `tests/test_suite.py` using `pytest` covering Database Integrity (exact tables/columns, foreign keys, cascade delete, isolated temp SQLite DB), Pydantic Validation (5/10 counts, <5/>10 rejection, invalid difficulty, invalid `correct_option`, duplicate options, blank/invalid subject/topic), Mock & LLM Service (all 5 subjects × Easy/Medium × counts 5/7/10, custom unseen topics, malformed JSON retry/error handling), and Scoring & Persistence (100%, partial, 0%, rounding, attempt retrieval with explanations).
> 2. Run `pytest -v`, harden any Streamlit state edge cases (switching quizzes, Focus Mode radio retention, empty DB states before seeding), and verify 100% pass.
> 3. Audit codebase security and `.gitignore` / `.env.example` hygiene.

### Outcome & Engineering Verification
- Hardened [app.py](app.py) by removing auto-seeding from `_init_session_state()` (preserving authentic empty-DB states before seeding), clearing stale `arena_radio_*` keys inside `_reset_arena_attempt()`, and clearing transient `seed_notice` banners after display.
- Authored [tests/test_suite.py](tests/test_suite.py) and ran `pytest -v`: **`58 passed in 10.29s`** covering isolated DB schemas/cascades, Pydantic bounds, all `30` subject/difficulty/count Mock combinations, custom unseen topic synthesis, mocked Live LLM fence stripping/repair/secret redaction, scoring/Markdown export, empty-DB & Focus Mode `AppTest` UI flows, and HTML escaping.
- Audited all repository files confirming zero hard-coded API keys, no `.env` file present, `.env` and `.venv/` excluded via [.gitignore](.gitignore), and clean `quiz_app.db` seed counts (`10` quizzes, `55` questions, `3` attempts).

---

## Prompt 5: Documentation & Submission Packaging

> **Prompt Text:**
> Generate complete, evaluator-ready documentation files directly in the repository: `README.md` (overview, Obsidian Academic & architectural highlights, stack badges, folder tree, Windows & Linux/macOS setup steps, Live vs. Mock explanation, DB schema summary, screenshot references), `PROMPT_HISTORY.md` (all 5 structured prompts and verified outcomes), `PROJECT_REPORT.md` (academic report covering all 9 mandatory sections in exact order), and `screenshots/.gitkeep` without committing `.env` or `.venv/`.

### Outcome & Engineering Verification
- Generated [README.md](README.md), [PROMPT_HISTORY.md](PROMPT_HISTORY.md), [PROJECT_REPORT.md](PROJECT_REPORT.md), and [screenshots/.gitkeep](screenshots/.gitkeep).
- Cross-checked all reported file paths, module symbols, database schemas, and `pytest` results directly against verified repository artifacts and command outputs.
