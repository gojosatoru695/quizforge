Now finish Workspace 3 — History & Review — and Workspace 4 — Database & Validation Lab. Also verify the sample-data seeding workflow. Read the assessment, AGENTS.md, audit, architecture and current db.py/scoring.py/views/history.py/views/lab.py/seed_db.py first.

SAVE THIS PROMPT VERBATIM to prompt_log/11_history_database_validation_lab.md before implementation.

PART A — HISTORY & REVIEW
Page title: “History & Review”. Description: “Explore saved attempts, compare performance and inspect question-level feedback.”

1. KPI SUMMARY
- Show Total Attempts, Average Score %, Best Subject and Quizzes Created.
- Use four cards only if each card has a sensible width; otherwise use a 2×2 layout. Labels must never wrap letter-by-letter.
- With an empty database, show zeros/neutral empty values—not fabricated metrics.

2. FILTERS
- Provide working filters for subject and fictional student.
- Filters must change the actual attempt list and selected-record choices.
- Provide “All subjects” and “All students” reset options.
- Do not hard-code sample counts or metrics.

3. ATTEMPTS LIST/TABLE
Display readable fields: attempt ID, date/time, student, subject, topic, score, percentage, unanswered and mastery tier where available.
- If the installed Streamlit version supports single-row selection reliably, it may be used. Otherwise use a selectbox with a clear labelled summary.
- Do not rely on unsupported dataframe selection APIs.
- Keep long tables contained. No page-wide horizontal scroll.

4. ATTEMPT REVIEW
When an attempt is selected, load its saved details from SQLite. Show every question with:
- question text;
- selected answer or “Not answered”;
- correct option and its text;
- correctness state;
- explanation.
Add “All questions / Incorrect only” filtering and a working Markdown review download.

5. EMPTY STATE
When there are no attempts, explain that a quiz must be taken before history appears. Include working actions: “Go to Student Arena”, “Go to Generate” and “Load sample data” where suitable. Do not show fake sample metrics.

PART B — DATABASE & VALIDATION LAB
Treat this as an evaluator-facing technical workspace. Keep it clean and inspectable; do not turn it into a giant wall of raw tables.

1. DATABASE STATUS
Show a compact summary:
- database path;
- exists/connected status;
- file size and modified time if available;
- counts for each table.
Use no more than three compact status cards in one row; detailed counts can appear in a table/list.

2. FIVE-TABLE SCHEMA
The target schema is:
- `quizzes`
- `questions`
- `attempts`
- `attempt_answers`
- `generation_logs`
Preserve exact mandatory columns from the detailed project specification:

`quizzes`: `quiz_id INTEGER PRIMARY KEY AUTOINCREMENT`, `subject TEXT NOT NULL`, `topic TEXT NOT NULL`, `difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium'))`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`.

`questions`: `question_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `question_text TEXT NOT NULL`, `option_a TEXT NOT NULL`, `option_b TEXT NOT NULL`, `option_c TEXT NOT NULL`, `option_d TEXT NOT NULL`, `correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D'))`, `explanation TEXT NOT NULL`.

`attempts`: `attempt_id` primary key autoincrement, `quiz_id` FK to quizzes with ON DELETE CASCADE, `student_name TEXT NOT NULL`, `score INTEGER NOT NULL`, `total_questions INTEGER NOT NULL`, `unanswered INTEGER NOT NULL DEFAULT 0`, `percentage REAL NOT NULL`, `attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`.

`attempt_answers`: `attempt_id` FK to attempts with ON DELETE CASCADE, `question_id` FK to questions with ON DELETE CASCADE, `selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D'))`, `is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1))`, composite primary key `(attempt_id, question_id)`.

`generation_logs`: `log_id` primary key autoincrement, `quiz_id` FK to quizzes with ON DELETE CASCADE, `mode TEXT NOT NULL` (LIVE_LLM / MOCK_MODE / SEED), `model_used TEXT`, `validation_status TEXT`, `latency_ms INTEGER`, `raw_json TEXT`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP`.

Also require indexes on `questions(quiz_id)`, `attempts(quiz_id)` and `attempt_answers(attempt_id)`. `PRAGMA foreign_keys=ON` must be enabled for every connection. Use parameterised SQL only.

If the actual schema differs:
- do not silently drop or rename data;
- create a verified backup first;
- implement a documented migration only if needed;
- preserve all quiz/question/attempt records that can be migrated;
- document old and new schema in docs/DB_MIGRATION.md;
- verify foreign keys, constraints and cascade delete after migration.

3. SCHEMA AND ER DISPLAY
- Show columns, SQLite types, primary-key status, foreign-key relationships and CHECK constraints.
- Show relationships among all five tables in a readable ER diagram. Use st.graphviz_chart only if the installed environment supports it without requiring a separate system Graphviz install. Otherwise show an accessible relationship map/text diagram; do not make setup fragile.
- Keep schema detail in expanders or sections with useful headings.

4. LIVE TABLE PREVIEW
- Table selector must be restricted to the exact five-table whitelist.
- Row limit default 50, with sensible min/max and clear controls.
- Use `get_table_preview()` or equivalent parameterised implementation. Never interpolate untrusted table names directly into SQL.
- Render readable dataframe columns. Avoid horizontal overflow of the whole workspace.

5. VALIDATION LAB
Add a scenario selector and working “Run validation test” action for:
- duplicate options;
- invalid correct_option “E”;
- only four questions when minimum is five;
- difficulty “Hard”;
- missing explanation;
- empty topic.
Feed each malformed object into the actual Pydantic model. Show the caught errors in a clean table with field path, message and offending value where safe. Show “FAILED AS EXPECTED” only when the validation failure actually occurs. If malformed data unexpectedly passes, show a failure state.

6. PARSER LAB
- Text area for raw model output.
- Provide one-click “Good JSON”, “Code-fenced JSON” and “Broken JSON” samples.
- Run the real extract_json/parser and Pydantic validation functions.
- On success, display validated QuizPayload JSON. On failure, show friendly errors.
- Escape user-pasted strings. Never render raw HTML or execute pasted content.
- Do not log or display API keys or secrets.

PART C — DETERMINISTIC SAMPLE DATA
Verify `seed_database(reset=False)` or the current equivalent:
- Creates exactly 10 base quizzes: five required subjects × Easy and Medium.
- Uses fixed seeds so output is deterministic.
- Creates 8–10 attempts using only Aarav Sharma, Meera Nair, Rohan Verma, Ananya Iyer and Kabir Singh.
- Score spread includes high scores, medium scores, below-50% scores and at least one attempt with unanswered questions.
- Clearly label the data fictional/sample in the UI and README.
- Seeding is idempotent: running twice must not add duplicates or change expected counts.
- Reset is explicit and must never run automatically at app startup.
- Print and save table row counts.

PART D — TESTS
Add/update tests for:
- dashboard statistics from DB data;
- subject/student filters actually change result sets;
- attempt selection loads all question details;
- review filter and Markdown download contents;
- empty history/lab states;
- five-table schema and mandatory columns;
- foreign keys on every connection;
- CHECK constraints;
- cascade delete quiz → questions, attempts, answers and generation logs;
- table preview whitelist rejects unknown names;
- parser good, code-fenced and malformed cases;
- each validation lab scenario;
- seed idempotency and expected data distribution;
- no duplicate seed data after app reruns.

Run pytest and AppTest/browser checks after implementation.

FINAL REPORT
Report History features, Database Lab features, actual table counts, schema/cascade/validation proof, seed idempotency proof, tests run and unresolved issues. Do not invent counts or say a scenario passed without executing it.
