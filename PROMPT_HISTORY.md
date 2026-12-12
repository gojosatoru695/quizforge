# Development Prompt History — QuizForge AI

All development prompts for **QuizForge AI** are archived verbatim in `prompt_log/` alongside this structured engineering summary. *(Note: `prompt_log/` contains prompts `01`–`06` and `08`–`13`; no `07_*` file was issued in this session history.)*

---

## Verbatim Prompt Archive Index (`prompt_log/`)

| Prompt File | Lifecycle Focus | Primary Artifacts / Modules Produced or Audited |
| :--- | :--- | :--- |
| [01_requirement_analysis.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/01_requirement_analysis.md) | Architecture specification, `.gitignore`, `.env.example`, `.streamlit/config.toml`, `.venv` & folder scaffold | `ARCHITECTURE.md`, `.gitignore`, `.env.example`, `requirements.txt`, `.streamlit/config.toml`, `.venv/`, module stubs |
| [02_schema_llm_mock.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/02_schema_llm_mock.md) | Configuration, Pydantic v2 contracts, delimited LLM prompts, Live/Mock service, 5 JSON question banks | `config.py`, `schemas.py`, `llm_prompts.py`, `llm_service.py`, `mock_bank.py`, `data/mock_bank/*.json` |
| [03_database_scoring_seed.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/03_database_scoring_seed.md) | 5-table SQLite schema (`PRAGMA foreign_keys = ON`), pure Python scorer, idempotent CLI/UI seeder | `db.py`, `scoring.py`, `seed_db.py`, `evidence/db_schema.txt`, `evidence/seed_counts.txt` |
| [04_design_system_studio.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/04_design_system_studio.md) | Initial Obsidian Academic styling, app shell, and Generate Studio (`DOM` verified) | `styles.py`, `app.py`, `views/studio.py`, `evidence/dev/00_dom_probe.png` |
| [05_arena_history_lab.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/05_arena_history_lab.md) | Initial Student Arena, History & Review, and Database & Validation Lab | `views/arena.py`, `views/history.py`, `views/lab.py` |
| [06_testing_qa_evidence.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/06_testing_qa_evidence.md) | Modular `pytest` suite, initial QA report, capture guide | `tests/test_*.py`, `docs/TEST_REPORT.md`, `screenshots/CAPTURE_GUIDE.md` |
| [08_app_shell_design_system.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/08_app_shell_design_system.md) | Productization polish: single compact left-sidebar nav, 111-line DOM-verified CSS, clean card grid | `app.py`, `styles.py`, `tests/test_app_smoke.py` |
| [09_generate_studio.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/09_generate_studio.md) | Refined Create a quiz workspace, 5 preset pills inside Studio, JSON schema inspector, launch callback | `views/studio.py`, `tests/test_generate_studio.py` |
| [10_student_arena_results.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/10_student_arena_results.md) | Hardened Student Arena Start panel, Focus/Exam state isolation, duplicate-submit token guard, Results UI | `views/arena.py`, `tests/test_student_arena_e2e.py` |
| [11_history_database_validation_lab.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/11_history_database_validation_lab.md) | Final History filters/ledger & 5-table DB/Validation/Parser Lab workflows | `views/history.py`, `views/lab.py`, `tests/test_history_lab_seed.py` |
| [12_full_qa_documentation_evidence.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/12_full_qa_documentation_evidence.md) | Final full `pytest` verification, adversarial/security audit, traceability matrix, documentation refresh | `tests/test_*.py`, `docs/REQUIREMENT_TRACEABILITY.md`, `docs/TEST_REPORT.md`, `README.md`, `ARCHITECTURE.md`, `PROJECT_REPORT.md`, `PROMPT_HISTORY.md` |
| [13_final_product_critique.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/prompt_log/13_final_product_critique.md) | Product director & Streamlit critique, P1/P2 UI/UX hierarchy polish, 12-step demo rehearsal & verdict | `views/{studio,arena,history,lab}.py`, `styles.py`, `tests/test_generate_studio.py`, `tests/test_student_arena_e2e.py`, `docs/TEST_REPORT.md`, `PROMPT_HISTORY.md` |

---

## Five-Stage Engineering Progression Summary

### Stage 1 · Requirement Analysis & Environment Foundation (`01_requirement_analysis.md`)
- Locked in Python `3.10+`, Streamlit `>=1.50`, SQLite (`quiz_app.db`), Pydantic v2, `python-dotenv`, `openai`, and `pytest`.
- Established strict `.gitignore` secret protection, `.env.example` OpenAI/Gemini/Groq/OpenRouter templates, Obsidian Academic `.streamlit/config.toml`, and isolated `.venv`.

### Stage 2 · AI Pipeline, Validation Contracts & Knowledge Design (`02` & `03`)
- Designed `schemas.py` (`QuizRequest`, `QuizPayload`, `MCQItem`) with whitespace normalization, minimum-letter guards, distinct option validation, and canonical `A/B/C/D` normalization.
- Authored delimited XML-tag prompt injection defenses in `llm_prompts.py`, 1-shot schema repair and redacted SDK error mapping in `llm_service.py`, and 120 curated MCQs across 5 CS/AI subjects + 20 fallback templates in `mock_bank.py`.
- Built the 5-table normalized SQLite layer (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`) with `PRAGMA foreign_keys = ON`, pure Python `scoring.py`, and idempotent `seed_db.py`.

### Stage 3 · Obsidian Academic Design System & Workspace Construction (`04`, `05`, `08`–`11`)
- Inspected live Streamlit `1.68.0` DOM hooks before writing concise additive CSS in `styles.py` paired with `html.escape()` single-string helpers.
- Consolidated workspace navigation into a single quiet left sidebar backed by `st.session_state["workspace"]` callbacks, separating domain logic cleanly out of `views/{studio,arena,history,lab}.py`.
- Eliminated Streamlit's hidden-widget state trap via nested `st.session_state["answers"][quiz_id][question_id]` persistence and duplicate-submission idempotency tokens.

### Stage 4 · Automated Verification, Security & QA Hardening (`06` & `12`)
- Expanded the test suite to `9` isolated modules (`98` passing pytest cases) covering schema bounds, all 120 curated items, mocked OpenAI JSON/repair/redaction paths, SQLite FK cascades, pure scoring edge cases, and `AppTest` smoke/E2E journeys.
- Executed `35` automated adversarial/workflow UI checks (XSS, SQLi strings, empty DB, all 6 Validation Lab scenarios, 3 Parser Lab samples) and `9` static security/robustness checks (`0` failures).

### Stage 5 · Submission Documentation & Evidence Packaging (`12_full_qa_documentation_evidence.md`)
- Reconciled all documentation (`README.md`, `ARCHITECTURE.md`, `PROJECT_REPORT.md`, `PROMPT_HISTORY.md`, `docs/TEST_REPORT.md`, `docs/REQUIREMENT_TRACEABILITY.md`, `screenshots/CAPTURE_GUIDE.md`) directly against the verified codebase and test outputs, explicitly flagging missing reference source docs (`docs/ASSESSMENT.md`, `AGENTS.md`) and browser-blocked manual screenshots.
