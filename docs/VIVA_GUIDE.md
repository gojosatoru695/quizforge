# QuizForge AI — Evaluation & Viva Walkthrough Guide

Use this quick reference during live assessment demonstrations and viva questions covering prompts, code flow, database design, and automated test cases.

---

## 1. End-to-End Code Flow (30-Second Summary)

1. **Startup (`app.py`):** Sets page config (`layout="wide"`), initializes core + Course Brain tables (`db.init_db()`, `db.init_course_brain_db()`), injects Obsidian Academic CSS (`styles.inject_css()`), and routes via `active_role` (`role_gate.py` -> `faculty_portal.py` or `student_portal.py`).
2. **Input Validation (`schemas.py`):** User form fields validate first against `QuizRequest` (Subject 2–60 chars, Topic 2–100 chars, ≥2 letters, no control chars, Difficulty `Easy`/`Medium`, 5–10 questions) before calling any AI or SQLite code.
3. **Generation (`llm_prompts.py` + `llm_service.py` + `mock_bank.py`):**
   - If `config.has_live_llm()` is True (for example local **Ollama `llama3.2:latest`** or OpenAI/Gemini/Groq/NVIDIA in `.env`), `llm_service.generate_quiz()` sends delimited `<subject_data>` / `<topic_data>` prompts, extracts raw JSON (`extract_json()`), validates with `QuizPayload`, and executes **at most 1 corrective repair call** if JSON/schema fails.
   - Otherwise (or when toggled to **Mock Mode**), `mock_bank.generate_mock_quiz()` deterministically resolves the subject, ranks topic tags (e.g., `Deadlocks`), shuffles options cleanly via seeded RNG, and validates via `QuizPayload`.
4. **Persistence (`db.py`):** `save_quiz()` atomically inserts into `quizzes`, `questions`, and `generation_logs` inside a single `PRAGMA foreign_keys = ON` transaction; deterministic join codes (`QF-00001`) map cleanly to `quiz_id`.
5. **Student Assessment & Scoring (`views/arena.py` + `scoring.py`):** Student answers persist in `st.session_state["student_answers"][student_name][quiz_id][question_id]` across Focus Mode <-> Exam Sheet transitions. `scoring.evaluate()` computes raw score, rounded percentage, mastery tier (`>=85` Mastery, `>=65` Proficient, `<65` Needs Revision), and optional non-stacking hint credit. `db.save_attempt()` writes `attempts`, `attempt_answers` (`NULL` if blank), and optional diagnostics atomically.

---

## 2. Why Every Key Architectural Choice Was Made

- **Why keep `quizzes` and `questions` columns unchanged while adding features?** Evaluators and automated DB tests expect exact mandatory columns (`quiz_id`, `subject`, `topic`, `difficulty`, `created_at`; `question_id`, `quiz_id`, `question_text`, `option_a..d`, `correct_option`, `explanation`). Putting workflow status (`quiz_workflow`), citations (`question_evidence`), hints (`attempt_question_diagnostics`), misconceptions (`question_misconceptions`), and mastery (`student_concept_mastery`) in companion FK tables guarantees **100% backward compatibility**.
- **Why use nested session dictionaries for answers?** Streamlit drops widget state whenever Focus Mode unmounts a question widget (Next/Previous) or switches to Exam Sheet. Storing selections inside `st.session_state["student_answers"][student][quiz_id]` via `on_change` preserves every selection cleanly per student and per quiz.
- **Why sanitize prompts with XML delimiters and `html.escape()`?** Subject/topic inputs and uploaded course files are **untrusted input**: `<subject_data>`, `<topic_data>`, and `<evidence_chunk>` prevent prompt instructions inside text from hijacking JSON output; `html.escape()` in `styles.py` blocks XSS in custom cards; `?` bindings + `_ALLOWED_TABLE_SET` prevent SQL injection.
- **Why keep Mock Mode?** External APIs can lack keys, hit rate limits, or fail offline. Clearly badged **MOCK MODE** makes every workflow (generation, grading, review, analytics) 100% demonstrable offline.

---

## 3. Sample Test Data & Test Suite Walkthrough (`tests/`)

- **Curated 5-Subject Seed (`seed_db.py`):** Populates **10 quizzes** (`Python Basics`, `SQL Fundamentals`, `Data Structures`, `Operating Systems`, `LLM Fundamentals` × both `Easy` and `Medium`) totaling `60` questions, `180` misconception mappings, and `35` fictional student attempts (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`, plus 25 demo profiles).
- **`157` Automated Pytest Checks across `18` Modules:** Every test runs against an isolated temp DB (`QUIZ_DB_PATH`) with zero network calls:
  - *Unit Validation:* `test_schemas.py`, `test_scoring.py`, `test_mock_engine.py`
  - *DB & Integrity:* `test_db.py`, `test_history_lab_seed.py`, `test_closed_loop_qa.py`
  - *AI & RAG Resilience:* `test_llm_service.py`, `test_course_brain_ingestion.py`, `test_course_brain_retrieval.py`, `test_receipts.py`
  - *End-to-End UI (`AppTest`):* `test_app_smoke.py`, `test_generate_studio.py`, `test_student_arena_e2e.py`, `test_portals_e2e.py`, `test_question_bank_and_galaxy.py`, `test_hint_ladder.py`, `test_misconception_dna.py`, `test_adaptive_and_healing.py`

---

## 4. Likely Evaluator Viva Questions & Crisp Answers

1. **"What happens if Live LLM returns markdown fences or broken JSON?"** -> `llm_service.extract_json()` strips prose/code fences; if `QuizPayload.model_validate()` still fails, `_request_completion` invokes `build_repair_prompt()` **once** with exact Pydantic field errors before raising a redacted `QuizGenerationError`.
2. **"Can a student see answers or change peer grades?"** -> No. Pre-submit screens render zero answer keys (`show_answer=False`), drafts remain hidden via `quiz_workflow.status = 'published'`, and attempts filter by active student profile.
3. **"Can editing a flawed question overwrite old student attempt history?"** -> No. `edit_question_versioned()` and Bank Health's `approve_repair_proposal()` clone a new question row (`supersedes_question_id`) and optionally retire the old question from future pickers while old `attempt_answers` keep the exact original text and key.
4. **"How do you prevent API key leaks?"** -> `.gitignore` excludes `.env`, `config.is_placeholder_key()` rejects placeholder keys cleanly, and `config.redact_secret()` scrubs bearer/`sk-`/`AIza`/`gsk_`/`nvapi-` tokens before any exception reaches the UI or logs (`test_api_key_never_leaks_in_error_messages`).
