FIRST: save the full text of this message, verbatim, to `prompt_log/03_database_scoring_seed.md`. Then read ARCHITECTURE.md; AGENTS.md rules apply.

TASK — persistence and scoring layers. No UI.

1. `db.py` (stdlib sqlite3; the file path comes from config.get_db_path(), default `quiz_app.db`):
   - get_conn(): context manager — row_factory = sqlite3.Row, `PRAGMA foreign_keys = ON` on every connection, commit on success, rollback on error, always closed. Parameterised queries only; table names for previews come from a whitelist.
   - init_db(): idempotent (CREATE TABLE / INDEX IF NOT EXISTS) creating
     a) quizzes — EXACTLY: quiz_id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, topic TEXT NOT NULL, difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium')), created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
     b) questions — EXACTLY: question_id INTEGER PRIMARY KEY AUTOINCREMENT, quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE, question_text TEXT NOT NULL, option_a TEXT NOT NULL, option_b TEXT NOT NULL, option_c TEXT NOT NULL, option_d TEXT NOT NULL, correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D')), explanation TEXT NOT NULL
        (mandatory columns: never rename, add or drop)
     c) attempts — attempt_id PK AUTOINCREMENT, quiz_id FK → quizzes ON DELETE CASCADE, student_name TEXT NOT NULL, score INTEGER NOT NULL, total_questions INTEGER NOT NULL, unanswered INTEGER NOT NULL DEFAULT 0, percentage REAL NOT NULL, attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
     d) attempt_answers — attempt_id FK → attempts ON DELETE CASCADE, question_id FK → questions ON DELETE CASCADE, selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D')), is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1)), PRIMARY KEY(attempt_id, question_id)
     e) generation_logs — log_id PK AUTOINCREMENT, quiz_id FK → quizzes ON DELETE CASCADE, mode TEXT NOT NULL (LIVE_LLM / MOCK_MODE / SEED), model_used TEXT, validation_status TEXT, latency_ms INTEGER, raw_json TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
     plus indexes on questions(quiz_id), attempts(quiz_id), attempt_answers(attempt_id).
   - Functions: save_quiz(payload, meta) -> quiz_id (ONE transaction: quiz + all questions + generation log); get_all_quizzes() (with question_count and attempt_count); get_quiz_with_questions(quiz_id); save_attempt(quiz_id, student_name, answers: dict[int, str | None]) -> attempt_id (scores through scoring.py; writes the attempt and per-question rows in one transaction; rejects unknown quizzes and blank names); get_all_attempts(); get_attempt_details(attempt_id) (attempt + quiz + per-question rows with chosen option, correct option, explanation); get_dashboard_stats() (total_attempts, avg_percentage, best_subject, quizzes_created, total_questions); table_counts(); get_table_preview(table, limit=50); get_schema_info() (columns, types, PK, FKs, CHECKs).
   - Timestamps are stored in UTC; a to_local(ts) helper converts for display only.

2. `scoring.py` (pure Python — no Streamlit, no DB): evaluate(questions, answers) -> ScoreResult(score, total, correct, incorrect, unanswered, percentage rounded to 1 decimal and 0 when total is 0, tier, per_question rows). Tiers: Mastery >= 85, Proficient >= 65, Needs Revision < 65. Also build_review_markdown(...) for the downloadable report.

3. `seed_db.py`: seed_database(reset=False) -> dict of row counts (callable from the UI) plus a CLI (`python seed_db.py`, `--reset`). Idempotent: running it twice changes nothing. It creates 10 quizzes — Python Basics, SQL Fundamentals, Data Structures, Operating Systems, LLM Fundamentals × Easy and Medium — through the mock engine with fixed seeds (mode SEED), and 8–10 attempts by fictional students (Aarav Sharma, Meera Nair, Rohan Verma, Ananya Iyer, Kabir Singh) with a deterministic spread of results: some 100%, some about 70%, some below 50%, one with unanswered questions. Print row counts per table.

4. Verify: run the seed twice (counts unchanged), then with --reset; save the schema dump to `evidence/db_schema.txt` and the counts to `evidence/seed_counts.txt`; prove that a foreign-key violation is rejected and that deleting a quiz cascades to its questions, attempts and answers.
Commit: `feat(db): sqlite schema, scoring engine, idempotent seed`.

REPORT BACK: schema summary, row counts, and the foreign-key/cascade proof.
