# QuizForge AI — Test & Quality Assurance Report

## 1. Automated Test Suite (`pytest`)

- **Command:** `.\.venv\Scripts\python.exe -m pytest -v`
- **Isolation:** Every test uses an isolated temporary SQLite database via `QUIZ_DB_PATH` (`tests/conftest.py`) and zero live network calls (`LLM_API_KEY=""` by default; `test_llm_service.py` uses an in-memory fake OpenAI client).
- **Result:** **72 passed in 9.30s** (0 failed, 0 skipped). Full log archived in [`evidence/pytest_output.txt`](../evidence/pytest_output.txt).

| Test Module | Coverage Scope | Cases Passed |
| --- | --- | --- |
| `tests/test_schemas.py` | Valid 5 & 10 question payloads, invalid counts (4, 11), invalid difficulty (`Hard`), `correct_option` normalization (`b`→`B`, rejects `E`), duplicate option detection, blank/whitespace/symbols/control-char rejection, duplicate question stems, `friendly_errors()` | 14 |
| `tests/test_mock_engine.py` | All 5 curated subjects × `Easy`/`Medium` × `5/7/10` counts, option shuffle `correct_option` remapping, topic relevance (`Operating Systems` + `"Deadlocks"`), unseen subject fallback (`"Quantum Computing"`), deterministic seeding, full 120-item bank integrity audit | 35 |
| `tests/test_llm_service.py` | Valid JSON, markdown fence + prose extraction, 1-shot automatic repair (`attempts == 2`), fail after 2nd attempt (`QuizGenerationError`), `response_format` unsupported fallback, missing-key labelled `MOCK_MODE`, API key redaction in `AuthenticationError` | 7 |
| `tests/test_db.py` | Exact 5-table PRAGMA schema (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`), `PRAGMA foreign_keys = ON`, `ON DELETE CASCADE`, `save_quiz` SQLite trigger atomicity rollback, `save_attempt` → `get_attempt_details` round trip, dashboard stats, table-preview whitelist, `seed_database` idempotency | 6 |
| `tests/test_scoring.py` | 100%, partial, 0%, and all-unanswered scoring, 1-decimal rounding (`71.4%`), boundary mastery tiers (`85.0`/`84.9`/`65.0`/`64.9`), zero questions (`0.0%`), `build_review_markdown` | 7 |
| `tests/test_app_smoke.py` | All 4 workspaces on empty DB and seeded DB without exceptions, blank subject UI validation error with 0 DB writes, Live-LLM failure → `"Switch to Mock Mode and retry"` recovery callback | 3 |
| **Total** | | **72 passed** |

---

## 2. Bugs Found & Fixed During QA

1. **Live-LLM Retry State Mutation Bug (`views/studio.py`):** Clicking `"Switch to Mock Mode and retry"` previously assigned `st.session_state["use_mock_mode"] = True` inside the button's `if` body *after* `_render_sidebar()` had already instantiated the `use_mock_mode` toggle widget, which raises `StreamlitAPIException`. Fixed by delegating the toggle flip and retry queueing (`_pending_mock_retry`) to an `on_click=_switch_to_mock_and_retry` callback executed prior to sidebar instantiation on rerun.
2. **Unhandled SQLite Exception Paths in UI (`app.py`, `views/studio.py`, `views/arena.py`, `views/history.py`, `views/lab.py`):** Wrapped `db.init_db()`, `db.table_counts()`, `db.save_quiz()`, `db.save_attempt()`, `seed_database()`, and workspace dispatch calls in explicit `sqlite3.Error` / `ValueError` handlers using `config.redact_secret()` and `render_alert("error", ...)` so no raw stack traces reach users.
3. **Legacy Test Module & Smoke Path Resolution (`tests/`):** Removed pre-refactor `tests/test_suite.py`; resolved `AppTest.from_file()` relative path lookup against `Path(__file__).resolve().parent.parent / "app.py"`; aligned duplicate-stem error assertion regex (`"duplicates"`) with `schemas.py`.

---

## 3. Manual / AppTest QA Matrix

Every functional scenario below (rows `QA-01` through `QA-26`) was executed end-to-end against an isolated temporary SQLite database via Streamlit's `AppTest` harness. Visual viewport confirmation and live DevTools console inspection (`QA-27`, `QA-28`) require manual verification because the built-in browser subagent stopped on host user takeover (`[BROWSER_USER_TAKEOVER]`); step-by-step instructions are in [`screenshots/CAPTURE_GUIDE.md`](../screenshots/CAPTURE_GUIDE.md).

| ID | Scenario | Steps | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| `QA-01` | Python Basics · Easy (Mock Mode) | Enter `Python Basics` / `Core Foundations`, `Easy`, `5`, click Generate | 5 schema-validated MCQs generated, labelled `MOCK MODE`, saved to DB | 5 MCQs generated, `Pydantic v2 Validated ✓` pill rendered, saved | **PASS** |
| `QA-02` | Python Basics · Medium (Mock Mode) | Same subject/topic with `Medium`, `5` | 5 Medium MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-03` | SQL Fundamentals · Easy (Mock Mode) | Subject `SQL Fundamentals`, `Easy`, `5` | 5 SQL Easy MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-04` | SQL Fundamentals · Medium (Mock Mode) | Subject `SQL Fundamentals`, `Medium`, `5` | 5 SQL Medium MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-05` | Data Structures · Easy (Mock Mode) | Subject `Data Structures`, `Easy`, `5` | 5 DSA Easy MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-06` | Data Structures · Medium (Mock Mode) | Subject `Data Structures`, `Medium`, `5` | 5 DSA Medium MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-07` | Operating Systems · Easy (Mock Mode) | Subject `Operating Systems`, `Easy`, `5` | 5 OS Easy MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-08` | Operating Systems · Medium (Mock Mode) | Subject `Operating Systems`, `Medium`, `5` | 5 OS Medium MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-09` | LLM Fundamentals · Easy (Mock Mode) | Subject `LLM Fundamentals`, `Easy`, `5` | 5 LLM Easy MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-10` | LLM Fundamentals · Medium (Mock Mode) | Subject `LLM Fundamentals`, `Medium`, `5` | 5 LLM Medium MCQs generated & saved | 5 MCQs generated, validated & saved | **PASS** |
| `QA-11` | Focus Mode Navigation & Answer Persistence | Launch quiz → choose A on Q1 → Next → choose B on Q2 → Previous | Q1 still shows A selected across reruns | `answers[quiz_id][qid] == "A"` and radio retained `"A"` | **PASS** |
| `QA-12` | Focus → Exam Sheet Mode Switch | Switch View Mode pill from `Focus Mode` to `Exam Sheet`, select C on Q3 | Q1=A, Q2=B stay selected alongside Q3=C | All 3 selections retained seamlessly | **PASS** |
| `QA-13` | Submit With Unanswered Questions | Click `Submit Quiz` with 2 unanswered → inspect warning → click `Submit Anyway` | Confirmation prompt shown, then Attempt persisted with `unanswered = 2` | Prompted cleanly; saved Attempt `#1` (`unanswered=2`, `20.0%`) | **PASS** |
| `QA-14` | Results `"Incorrect Only"` Filter | In Assessment Results toggle segmented control to `Incorrect Only` | Only incorrect and unanswered questions remain visible | Rendered missed items cleanly without error | **PASS** |
| `QA-15` | Retake Quiz Flow | Click `Retake Quiz` on Results screen | Current quiz answers cleared, returned to Q1, earlier DB attempt preserved | Answers reset (`{}`), `arena_q_index=0`, earlier attempt intact | **PASS** |
| `QA-16` | History & Review Ledger | Open `History & Review`, select saved attempt | KPI row updated; full question-by-question review rendered | KPIs rendered; Attempt `#1` breakdown loaded cleanly | **PASS** |
| `QA-17` | Validation Lab — All 6 Fault Payloads | Select & run all 6 scenarios (`Duplicate options`, `correct_option "E"`, `Only 4 questions`, `Difficulty "Hard"`, `Missing explanation`, `Empty topic`) | Every payload fails `QuizPayload.model_validate` with `FAILED AS EXPECTED` + structured violation table | All 6 rejected (`1 violation(s) caught` each) | **PASS** |
| `QA-18` | Parser Lab — Good & Broken Outputs | Load fenced JSON sample → Extract & Validate; load broken JSON sample → Extract & Validate | Good sample extracts & validates; broken sample renders friendly errors | `ok=True` on good sample; `ok=False` with formatted errors on broken sample | **PASS** |
| `QA-19` | Input Validation — Blank Subject | Leave subject empty (`""`), click Generate | Inline `"Subject: cannot be blank"` alert; 0 rows written to SQLite | Rejected cleanly; DB counts unchanged | **PASS** |
| `QA-20` | Input Validation — Oversized Input | Enter 65-char Subject + 105-char Topic, click Generate | Inline max-length error; 0 DB writes | Rejected (`Subject: must be at most 60...`); DB unchanged | **PASS** |
| `QA-21` | Edge Input — Emoji Text | Enter `Python 🐍 Basics` / `🚀 Comprehensions & Sets` | Accepted cleanly without encoding/DB errors | Quiz generated & stored in SQLite | **PASS** |
| `QA-22` | Adversarial Input — SQL Injection | Enter topic `'; DROP TABLE quizzes; --` | Parameterized SQL treats input as inert literal text; all tables preserved | Quiz stored safely with literal topic string; DB intact | **PASS** |
| `QA-23` | Adversarial Input — HTML / XSS Injection | Enter topic `<script>alert(1)</script> Defense` | Escaped via `html.escape()` (`&lt;script&gt;...`) before HTML markup | Rendered inert escaped text; raw `<script>` absent from rendered HTML | **PASS** |
| `QA-24` | Input Validation — Symbols / Digits Only | Enter subject `12345!!!` | Rejected cleanly (`needs at least 2 letters`); 0 DB writes | Rejected cleanly; DB unchanged | **PASS** |
| `QA-25` | Live-LLM Failure → Mock Retry Recovery | Set `LLM_API_KEY` + unreachable local endpoint (`http://127.0.0.1:1/v1`), uncheck Mock Mode, Generate → click `"Switch to Mock Mode and retry"` | Redacted friendly error shown; clicking retry flips sidebar toggle & succeeds in Mock Mode | Error redacted secret; retry produced `MOCK MODE` quiz cleanly | **PASS** |
| `QA-26` | Cross-Quiz Answer Isolation | Answer quiz A, switch selector to quiz B, switch back | Answers scoped by `answers[quiz_id]` with zero leakage | Verified isolated per-quiz dictionaries | **PASS** |
| `QA-27` | Live Browser Console Cleanliness | Open app in browser DevTools across all 4 workspaces | Zero uncaught console errors or unhandled JS exceptions | **PENDING MANUAL CONFIRMATION** (browser subagent stopped on `[BROWSER_USER_TAKEOVER]`; see [`CAPTURE_GUIDE.md`](../screenshots/CAPTURE_GUIDE.md)) | **PENDING** |
| `QA-28` | Responsive Layout (~1000px & ~1400px) | Inspect button rows, KPI cards, and radio options at ~1000px & ~1400px | Zero overlapping text, broken overflow, or truncated buttons | **PENDING MANUAL CONFIRMATION** (`~1400px`/`~1000px` live browser check interrupted by takeover; CSS checked statically) | **PENDING** |

---

## 4. Hardening Checklist

| Check | Outcome | Evidence |
| --- | --- | --- |
| Zero raw tracebacks reach UI | **PASS** | Top-level and per-operation `sqlite3.Error` / `ValueError` / `QuizGenerationError` handlers in `app.py`, `views/studio.py`, `views/arena.py`, `views/history.py`, `views/lab.py` render `render_alert(...)` with `config.redact_secret()`. |
| Every DB & LLM call has friendly failure path | **PASS** | Verified via `test_live_llm_failure_offers_switch_to_mock_and_retry_without_crash`, `test_db.py` atomicity/FK tests, and guarded UI calls. |
| Secret scan (`sk-`, `AIza`, `api_key = "..."`) | **PASS** | Scanned tracked files (`git ls-files`) & workspace code: only 2 intentional placeholder strings (`"sk-your-key"`, `"sk-your-api-key"`) inside `_PLACEHOLDER_KEYS` in `config.py`; zero real keys anywhere. |
| `.env` untracked & gitignored | **PASS** | `git check-ignore .env` exits `0` (ignored); `.env` not in `git ls-files`; `.env` not present in workspace. |
| Unique widget keys | **PASS** | AST scan of `app.py` and `views/*.py` found `43` static widget keys with `0` duplicates; dynamic radio keys are namespaced as `arena_radio_{quiz_id}_{question_id}`. |
| Browser console & ~1000px/~1400px live check | **PENDING** | Interrupted by `[BROWSER_USER_TAKEOVER]` before page walkthrough; manual capture instructions provided in [`screenshots/CAPTURE_GUIDE.md`](../screenshots/CAPTURE_GUIDE.md). |
