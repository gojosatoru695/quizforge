The four workspaces and core workflows are now implemented. Act as a strict QA lead, security reviewer and academic submission reviewer. This stage is for verification, fixing defects, documentation and evidence—not for adding unrelated features.

Read docs/ASSESSMENT.md, AGENTS.md, docs/REQUIREMENT_TRACEABILITY.md, docs/UI_REBUILD_AUDIT.md, docs/UI_UX_BLUEPRINT.md, ARCHITECTURE.md and current tests first.

SAVE THIS PROMPT VERBATIM to prompt_log/12_full_qa_documentation_evidence.md before work.

A. AUTOMATED TEST SUITE
Create or complete the following pytest modules (or preserve equivalent well-structured test files):

1. `tests/test_schemas.py`
- valid 5- and 10-question payloads pass;
- 4 and 11 questions fail;
- invalid difficulty Hard fails;
- correct_option “b”, “ B ” and “B)” normalise to B;
- correct_option E fails;
- options are distinct after case/whitespace normalisation;
- blank subject/topic, whitespace-only and symbols-only values fail;
- too-short/too-long values and control characters fail;
- duplicate question text fails;
- errors are human-readable.

2. `tests/test_mock_engine.py`
- all five subjects × Easy/Medium × counts 5, 7, 10 validate;
- each curated item validates against MCQItem;
- question text is unique;
- answer options are distinct;
- explanation length constraints hold;
- option shuffling keeps the correct answer mapped to the correct text;
- Operating Systems / Deadlocks ranks tagged deadlock questions first;
- unseen subject returns valid fallback output with a clear notice;
- same seed produces the same quiz;
- audit every curated bank item.

3. `tests/test_llm_service.py`
Use a fake OpenAI client; no network calls:
- valid JSON;
- code-fenced JSON;
- malformed JSON followed by valid repair (`attempts == 2`);
- malformed twice raises QuizGenerationError;
- missing key uses clearly labelled MOCK_MODE;
- auth, timeout, rate-limit and network errors are friendly;
- API key never appears in error strings, UI messages or captured logs.

4. `tests/test_db.py`
- exact five table names and mandatory columns;
- types, primary keys, foreign keys and CHECK constraints;
- foreign keys enabled for every connection;
- cascade delete;
- save_quiz is atomic;
- save_attempt and get_attempt_details round trip;
- unanswered answers persist as NULL;
- dashboard stats accurate;
- table preview rejects unknown table names;
- seed idempotency;
- all tests use a temporary database via QUIZ_DB_PATH.

5. `tests/test_scoring.py`
- 100%, partial, 0%, all unanswered;
- percentage rounding to 1 decimal;
- tier boundaries at 65 and 85;
- zero-question edge case;
- correct/incorrect/unanswered counts.

6. `tests/test_app_smoke.py`
- Streamlit AppTest starts without exceptions on empty and seeded DB;
- each workspace renders;
- blank subject shows inline validation and writes nothing;
- active navigation works;
- no duplicate quiz submission;
- no crash when database is empty.

7. Keep/add end-to-end tests for answer persistence, Focus/Exam switching, quiz isolation, retake, history selection, and report generation.

Run `python -m pytest -v`. Fix every failure at its root cause. Do not delete or weaken tests to get a green result. Save real test output to `evidence/pytest_output.txt`.

B. MANUAL QA MATRIX
Create/update `docs/TEST_REPORT.md` with columns: ID, scenario, steps, expected result, actual result, status PASS/FAIL/BLOCKED, evidence reference.
Include:
- all five subjects × both difficulty levels in Mock Mode;
- counts 5, 7 and 10;
- Generate → Launch → Arena → submit → History;
- Focus Mode, Previous/Next, question-jump controls and Exam Sheet;
- in-progress persistence after navigating away and back;
- unanswered confirmation;
- duplicate-submit protection;
- retake without deleting old attempts;
- Incorrect Only review;
- Markdown and JSON downloads;
- all six Validation Lab scenarios;
- Parser Lab good, code-fenced and broken samples;
- empty DB in all four workspaces;
- missing/invalid API key and Mock fallback;
- oversized, whitespace-only, symbols-only, emoji, SQL-injection-like and HTML-injection input;
- sample seed idempotency;
- database cascade behaviour.
Only mark PASS when actually performed. Where manual browser QA is blocked, say BLOCKED and add the exact manual steps.

C. SECURITY AND ROBUSTNESS AUDIT
Verify and fix:
- no hard-coded keys or secrets;
- `.env` is ignored and untracked;
- `.env.example` contains placeholders only;
- no secrets in logs, UI, exception strings or prompt history;
- every SQL value is parameterised;
- table preview uses a whitelist;
- user/LLM text is HTML-escaped;
- raw model output is treated as untrusted;
- no `eval`, unsafe dynamic execution or injected JavaScript;
- no raw traceback is shown to users;
- database/LLM errors have friendly user messages;
- foreign keys enabled for every DB connection;
- widget keys are unique;
- no double-save path;
- no horizontal page overflow;
- no browser console errors when browser tooling is available.
Run a tracked-file secret scan for common key patterns such as `sk-`, `AIza`, and assignments like `api_key = "..."`. Report false positives carefully; do not print any actual secret.

D. RESPONSIVE AND VISUAL QA
Inspect the running app at:
- 1440×900;
- 1280×800;
- 1024×768;
- a narrow/collapsed-sidebar view if supported by the installed Streamlit version.
At each size inspect:
- one clear navigation system;
- compact readable sidebar;
- page title and first action visible near the top;
- no KPI label wrapping one letter at a time;
- no clipped buttons or fields;
- no competing CTA hierarchy;
- no page-wide horizontal overflow;
- table remains contained;
- Focus Mode stays readable;
- Exam Sheet remains scannable;
- error, disabled, loading and success states are distinct;
- colour contrast and focus states;
- no CSS based on guessed selectors.
Do not claim a viewport was tested unless it was actually inspected. If browser automation is not available, record visual QA as manual pending; AppTest does not prove CSS/layout appearance.

E. REQUIRED SCREENSHOT EVIDENCE
Capture the following clean app screenshots into `screenshots/` as PNGs if browser tooling permits:
1. `01_app_running.png` — Generate workspace, brand and sidebar visible.
2. `02_database_tables_created.png` — Database Lab schema and table counts.
3. `03_quiz_generated.png` — generated quiz with mode and validation status visible.
4. `04_structured_question_valid.png` — Pydantic inspector expanded with validated JSON/schema evidence.
5. `05_take_quiz_focus_mode.png` — Student Arena Focus Mode with question progress.
6. `06_quiz_submitted_score.png` — result dashboard with score and mastery tier.
7. `07_review_incorrect_only.png` — incorrect-only review state.
8. `08_history_review.png` — previous attempt selected with question-level explanation.
9. `09a_input_validation_error.png` — blank/invalid Generate input with inline error.
10. `09b_pydantic_failure_lab.png` — validation failure table and FAILED AS EXPECTED indicator.

Capture screenshots from the running app, not the Antigravity editor. Close browser devtools, operating-system notifications and unrelated overlays. Use realistic fictional demo data. If Antigravity/browser screenshots cannot be copied into the repository, create `screenshots/CAPTURE_GUIDE.md` with exact click paths and inputs for all ten states. Do not create empty or fabricated PNG placeholders.

F. DOCUMENTATION — ACCURATE AND COMPLETE
Update/create:

1. `README.md`
- project overview and business scenario;
- features actually implemented;
- architecture and module tree;
- tech stack;
- Windows PowerShell setup and commands;
- create/activate `.venv`;
- install `requirements.txt`;
- configure `.env` using `.env.example`;
- explain Live LLM vs Mock Mode clearly;
- seed sample data;
- run `streamlit run app.py`;
- run `python -m pytest -v`;
- database five-table overview;
- screenshots section linking to exact filenames;
- limitations and known issues.

2. `ARCHITECTURE.md`
- module responsibilities;
- data-flow diagram: input → QuizRequest → Live LLM or Mock engine → JSON extraction → Pydantic validation → SQLite → UI → scoring → attempts/review;
- Mermaid ER diagram for five tables;
- error handling for invalid input, missing/invalid key, timeout/rate limit, malformed JSON, schema violation, empty DB and DB failure;
- assumptions and scope limits: single-user demo, no authentication, fictional data only, LLM output untrusted.

3. `PROMPT_HISTORY.md`
- log all actual prompts used in this development, including the original project prompts and prompts 07–12;
- use exact prompt names and outcomes;
- do not claim prompts were executed if they were not;
- keep full verbatim prompts in `prompt_log/` and reference them.

4. `PROJECT_REPORT.md`
Use the assessment's required sections in this exact order:
1. Problem Statement
2. Features Implemented
3. Application Architecture / Workflow
4. Database or Knowledge-Base Design
5. Screenshots
6. Prompts Used
7. Testing Performed
8. Limitations and Improvements
9. Learning Outcomes
Include the Mermaid/ASCII workflow, five-table schema and relationships, screenshot slots/captions, real tests and honest results. Do not inflate claims.

5. `docs/REQUIREMENT_TRACEABILITY.md`
Update statuses and evidence paths based on the final state. Every official assessment and rubric item must have a status and proof or an explicit gap.

G. GIT AND FINAL VERIFICATION
- Confirm `.gitignore` covers `.env`, `.venv/`, `venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `quiz_app.db`, `*.db-journal`, `.DS_Store` and any other runtime DB files.
- Confirm `.env` and runtime DB are not tracked.
- Run all tests one final time and save output.
- Run the app and verify startup.
- Inspect `git status` and recent commits.
- Commit only if project rules require it; never include secrets or runtime databases.

FINAL REPORT
Give exact pytest passed/failed counts, manual QA pass/fail/blocked counts, actual viewports inspected, screenshots created/missing, docs updated, security scan result, git status and unresolved issues. Be completely honest about unperformed visual or live-LLM tests.
