# Development Prompt History — QuizForge AI

All prompts used during AI-assisted engineering are organized below in the exact **5-Prompt Skill Lab Evaluation Structure** (`25 Marks`), paired with verbatim logs archived in `prompt_log/` (`01`–`06`, `08`–`13`).

---

## Core 5-Prompt Progression (Skill Lab Rubric Mapping)

### Prompt 1 — Requirement Analysis & Role Definition *(5 Marks)*
**Verbatim Source:** [`prompt_log/01_requirement_analysis.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/01_requirement_analysis.md)

- **Role Assigned:** Principal Full-Stack AI Engineer and UI/UX Systems Architect designing **QuizForge AI** for university faculty and undergraduates on Python `3.10+`, Streamlit, SQLite (`quiz_app.db`), Pydantic v2, `python-dotenv`, and OpenAI-compatible LLM endpoints.
- **Prompt Objective:** Analyze functional, database, workflow, security, and testing constraints before writing code; map every assessment requirement to concrete modules, failing conditions, and tests inside `ARCHITECTURE.md`; configure `.gitignore`, `.env.example`, `requirements.txt`, and `.streamlit/config.toml`.
- **Verification Outcome:** Locked mandatory 5-table constraints (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`), secret-free `.env` workflow, and Windows PowerShell setup scripts.

---

### Prompt 2 — System Prompt, Workflow & Schema Design *(5 Marks)*
**Verbatim Source:** [`prompt_log/02_schema_llm_mock.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/02_schema_llm_mock.md)

- **System Instruction Design (`llm_prompts.py`):** Instructed the LLM to act as an experienced university lecturer generating unambiguous undergraduate MCQs matching exact JSON field keys (`question_text`, `option_a`–`option_d`, `correct_option`, `explanation`), forbidding "All/None of the above", separating `Easy` (recall/fundamentals) from `Medium` (applied scenarios/misconception distractors), and isolating untrusted user fields inside `<subject_data>` and `<topic_data>` delimiters.
- **Structured Validation (`schemas.py`):** Created strict Pydantic v2 models (`MCQItem`, `QuizPayload`, `QuizRequest`) enforcing 5–10 items, normalized `A/B/C/D` keys, distinct case-insensitive options, letter/length bounds, and human-readable `friendly_errors()`.
- **Offline Mock Fallback (`mock_bank.py` + `llm_service.py`):** Designed clearly badged `MOCK MODE` backed by `120` curated MCQs across all 5 assessment subjects + `20` fallback templates, `extract_json()`, 1-shot schema repair (`build_repair_prompt()`), and secret redaction.

---

### Prompt 3 — Database / Knowledge-Base Design *(Database & Scoring Foundation)*
**Verbatim Source:** [`prompt_log/03_database_scoring_seed.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/03_database_scoring_seed.md)

- **Relational Schema (`db.py`):** Preserved mandatory `quizzes` and `questions` columns with `PRAGMA foreign_keys = ON`, `CHECK` constraints, cascade deletes, FK indexes, normalized `attempts` / `attempt_answers` / `generation_logs`, and idempotent closed-loop extensions (`Course Brain`, `Receipts`, `Hint Ladder`, `Misconception DNA`, `Adaptive Compass`).
- **Deterministic Grading & Seeder (`scoring.py`, `seed_db.py`):** Built pure-Python evaluation (`Raw Score`, percentage rounded cleanly to 1 decimal, mastery tiers) and idempotent seeding across all 5 subjects × `Easy`/`Medium` using fictional student profiles only.

---

### Prompt 4 — Application & Feature Generation *(10 Marks)*
**Verbatim Sources:** [`prompt_log/04_design_system_studio.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/04_design_system_studio.md), [`05_arena_history_lab.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/05_arena_history_lab.md), [`08_app_shell_design_system.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/08_app_shell_design_system.md)–[`11_history_database_validation_lab.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/11_history_database_validation_lab.md)

- **Dual-Portal Architecture & Features (`app.py`, `styles.py`, `views/*`, `services/*`):**
  - Built **Obsidian Academic** theme via `.streamlit/config.toml` + DOM-verified additive CSS and HTML-escaped card helpers.
  - Separated **Faculty Portal** (AI Quiz Generator, Course-Grounded Receipts, Manual Quiz Builder, Course Brain & Knowledge Galaxy, Question Bank & Self-Healing, Results & Analytics, Misconception Radar, Database & Validation Lab) from **Student Portal** (Discover/Join `QF-xxxxx`, Focus Mode & Exam Sheet with isolated session state, Hint Ladder, Mistake Autopsy, Adaptive Practice, Daily 5, Attempt History, Progress).
  - Integrated OpenAI-compatible Live LLM providers (including local **Ollama**, OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM) with seamless Mock Mode fallback.

---

### Prompt 5 — Testing, Debugging & Improvement *(5 Marks)*
**Verbatim Sources:** [`prompt_log/06_testing_qa_evidence.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/06_testing_qa_evidence.md), [`12_full_qa_documentation_evidence.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/12_full_qa_documentation_evidence.md), [`13_final_product_critique.md`](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/13_final_product_critique.md)

- **Automated Verification (`tests/`):** Constructed `157` isolated `pytest` + `AppTest` checks across `18` modules proving schema bounds, 120 curated MCQs, fake/malformed LLM JSON repair & key redaction, SQLite FK cascades & migration idempotence, corrupt binary upload rejection, Focus/Exam state isolation, Hint Ladder anti-leak checks, Misconception DNA privacy, and Adaptive/Self-Healing immutability.
- **Debugging Fixes Applied:** Caught and resolved Streamlit hidden-widget state drops via `st.session_state["student_answers"][student][quiz_id]`, fixed post-widget callback ordering in Knowledge Galaxy gap-fill recovery, hardened Hint Rung 1 against section-heading answer spoilers, and wrapped corrupted `.xlsx` uploads cleanly.

---

## Complete Verbatim Archive (`prompt_log/`)

| Prompt Log File | Development Phase | Primary Modules / Outputs |
| :--- | :--- | :--- |
| [01_requirement_analysis.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/01_requirement_analysis.md) | Requirement analysis, env setup & scaffold | `ARCHITECTURE.md`, `.gitignore`, `.env.example`, `requirements.txt` |
| [02_schema_llm_mock.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/02_schema_llm_mock.md) | Config, Pydantic v2, delimited prompt, LLM & mock bank | `config.py`, `schemas.py`, `llm_prompts.py`, `llm_service.py`, `mock_bank.py` |
| [03_database_scoring_seed.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/03_database_scoring_seed.md) | Relational SQLite schema, scoring, cohort seeder | `db.py`, `scoring.py`, `seed_db.py`, `evidence/db_schema.txt` |
| [04_design_system_studio.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/04_design_system_studio.md) | Initial Obsidian Academic shell & Generate UI | `styles.py`, `app.py`, `views/studio.py` |
| [05_arena_history_lab.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/05_arena_history_lab.md) | Initial Student Arena, History & DB Validation Lab | `views/arena.py`, `views/history.py`, `views/lab.py` |
| [06_testing_qa_evidence.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/06_testing_qa_evidence.md) | Automated `pytest` suite & initial QA verification | `tests/test_*.py`, `docs/TEST_REPORT.md` |
| [08_app_shell_design_system.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/08_app_shell_design_system.md) | Single-sidebar Obsidian Academic redesign | `app.py`, `styles.py`, `tests/test_app_smoke.py` |
| [09_generate_studio.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/09_generate_studio.md) | Faculty authoring presets & JSON schema inspector | `views/faculty_builder.py`, `tests/test_generate_studio.py` |
| [10_student_arena_results.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/10_student_arena_results.md) | Focus/Exam persistence, partial confirm, results | `views/arena.py`, `tests/test_student_arena_e2e.py` |
| [11_history_database_validation_lab.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/11_history_database_validation_lab.md) | Cohort analytics filters & Pydantic Validation Lab | `views/history.py`, `views/lab.py`, `tests/test_history_lab_seed.py` |
| [12_full_qa_documentation_evidence.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/12_full_qa_documentation_evidence.md) | Full QA suite, security audit & submission docs | `docs/*`, `PROJECT_REPORT.md`, `README.md` |
| [13_final_product_critique.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/13_final_product_critique.md) | Senior product & UX inspection polish | `views/*`, `styles.py`, `docs/TEST_REPORT.md` |
