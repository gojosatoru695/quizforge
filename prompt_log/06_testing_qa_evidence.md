FIRST: save the full text of this message, verbatim, to `prompt_log/06_testing_qa_evidence.md`. Then read ARCHITECTURE.md (the traceability matrix); AGENTS.md rules apply.

TASK — prove it works, harden it, and capture the evidence the assessment requires.

1. Automated tests (pytest; every test uses a temporary DB via QUIZ_DB_PATH; no network calls):
   - test_schemas.py: valid 5- and 10-question payloads pass; 4 and 11 questions fail; difficulty "Hard" fails; correct_option "E" fails while "b" normalises to "B"; duplicate options fail; blank / whitespace / symbols-only subject or topic fail; duplicate question text fails.
   - test_mock_engine.py: all 5 subjects × Easy/Medium × counts 5/7/10 give valid quizzes; shuffling keeps correct_option pointing at the right text; topic "Deadlocks" ranks deadlock-tagged questions first; an unseen subject ("Quantum Computing") returns a valid quiz with the generic-template notice; same seed → same quiz; an audit of every curated question (valid, distinct options, no duplicate text, explanation length).
   - test_llm_service.py (fake OpenAI client): valid JSON; code-fenced JSON; malformed then valid repair (attempts == 2); malformed twice → QuizGenerationError; missing key → labelled MOCK_MODE; the API key never appears in any error message.
   - test_db.py: tables and mandatory columns exactly as specified (PRAGMA), foreign keys enforced, cascade delete, save_quiz atomicity (a failure mid-save leaves nothing behind), save_attempt → get_attempt_details round trip, dashboard stats, the preview whitelist rejects unknown tables, seed idempotency.
   - test_scoring.py: 100%, partial, 0%, all unanswered, rounding to 1 decimal, tier boundaries at 65 and 85, zero questions.
   - test_app_smoke.py (streamlit.testing.v1.AppTest, setting st.session_state["workspace"] for each workspace): starts with no exception on an empty and on a seeded DB; every workspace renders; a blank subject shows an error and writes nothing.
   Run `pytest -v`, fix each failure at its root cause (never by weakening a test), repeat until everything passes, and save the output to `evidence/pytest_output.txt`.

2. Manual QA matrix → `docs/TEST_REPORT.md` (ID, scenario, steps, expected, actual, PASS/FAIL): the 5 subjects × Easy and Medium through the real UI in Mock Mode; Focus vs Exam Sheet; submit with unanswered; retake; History review; each Validation Lab scenario; blank, oversized, emoji, SQL-injection and HTML-injection inputs; the Live-LLM failure path (an invalid key set only in the environment for that test → friendly error → Switch to Mock Mode). Fix every bug found, then update the actual/status columns.

3. Hardening checklist — verify and fix: no raw tracebacks reach the UI; every DB and LLM call has a friendly failure path; no secrets in code, logs or UI (scan tracked files for key patterns such as sk-…, AIza…, api_key = "…"); .env is untracked; widget keys are unique; no browser-console errors; the layout is usable at ~1000px and ~1400px.

4. Evidence — with the browser subagent (/browser) reach each state and capture a screenshot named exactly:
   01_app_running (Generate workspace, sidebar visible) · 02_database_tables_created (Database Lab: schema + counts) · 03_quiz_generated (pills + question cards) · 04_structured_question_valid (Pydantic inspector open beside the cards) · 05_take_quiz_focus_mode · 06_quiz_submitted_score (results dashboard) · 07_review_incorrect_only · 08_history_review (a past attempt loaded) · 09a_input_validation_error (blank subject) · 09b_pydantic_failure_lab (validation-failure table).
   Copy the images into `screenshots/` as .png under those names if your tools allow it; otherwise write `screenshots/CAPTURE_GUIDE.md` with the exact click-path and sample inputs for each shot so I can capture them myself.
Commit: `test: full test suite, QA report and screenshot evidence`.

REPORT BACK: test counts and results, bugs found and fixed, and which screenshots are still missing.
