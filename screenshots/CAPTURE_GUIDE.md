# Screenshot & Live Browser QA Capture Guide

Automated Playwright walkthroughs could not capture the 10 final screenshots on disk because browser automation was stopped via host user takeover (`[BROWSER_USER_TAKEOVER]`) upon opening `http://localhost:8501`. Use this exact click-path guide to capture the 10 PNG files into `screenshots/` and inspect live browser DevTools Console + responsive viewports (`~1000px`, `1280x800`, and `1440x900`).

## Prerequisites (Windows PowerShell)

1. Ensure the SQLite database is freshly seeded:
   ```powershell
   .\.venv\Scripts\python.exe seed_db.py --reset
   ```
2. Launch Streamlit (if not already listening on port `8501`):
   ```powershell
   .\.venv\Scripts\streamlit.exe run app.py
   ```
3. Open `http://localhost:8501` in Chromium/Edge/Chrome at **1440×900**, open **Developer Tools → Console**, and verify zero uncaught console errors during navigation across all four workspaces.

---

## Required Screenshots (Exact Filenames in `screenshots/`)

| # | Output Filename | Exact Click-Path & Sample Inputs | What Must Be Visible |
| :--- | :--- | :--- | :--- |
| 1 | `screenshots/01_app_running.png` | Navigate to `http://localhost:8501` on **Generate** (`nav_generate`) with left sidebar expanded (`1440x900`). | Compact sidebar (`OBSIDIAN ACADEMIC`, `QuizForge AI`, 4 workspace nav buttons, `Engine` card with `MOCK MODE` pill, `Demo & engine controls` expander) + `Create a quiz` panel with 5 quick-fill subject presets and `Ready to Build — Configure Above` onboarding cards. |
| 2 | `screenshots/09a_input_validation_error.png` | In **Generate**, clear **Subject** (`""`), keep **Topic / Lecture Module** non-empty (`Functions, Scope & Lists`), and click **Generate Structured Quiz**. | Red inline `Invalid Quiz Parameters` alert displaying `Subject: cannot be blank` with no traceback and no DB save. |
| 3 | `screenshots/03_quiz_generated.png` | Click preset pill **Python Basics**, keep **Difficulty = Easy** and **Number of Questions = 5**, click **Generate Structured Quiz**. Briefly test viewport width around `~1000px` and `1280x800` to confirm `"Launch this quiz"` and `"Export JSON"` labels do not truncate, then restore `1440x900`. | Metadata pills (`MOCK MODE (Demo-Safe)`, `Pydantic v2 Validated ✓`, latency ms, `Saved · Quiz #id`, `Model: mock-bank-v2`), Engine Notice, `Launch this quiz` + `Export JSON` buttons, `Faculty answer key` toggle (off), and clean MCQ cards with `A/B/C/D` monospace keycaps. |
| 4 | `screenshots/04_structured_question_valid.png` | On the generated quiz above, switch ON **Faculty answer key** and expand **Pydantic JSON & Validation Inspector**. | Mint-highlighted correct answers + `Faculty Rationale` on MCQ cards alongside the expanded Pydantic KPI grid, indented `QuizPayload` JSON (`st.code`), and `QuizPayload` JSON schema. |
| 5 | `screenshots/05_take_quiz_focus_mode.png` | Click **Launch this quiz** (switches to **Student Arena** Start Panel with the newly saved quiz preselected). Keep Student Name = `Aarav Sharma` and View Mode = `Focus Mode`, click **Begin quiz**. Select an option on Q1, click **Next →** to Q2, and select an option on Q2. | Quiz header (`Python Basics`, `Easy`, `5 Questions`, `Student: Aarav Sharma`), `Focus Mode` / `Exam Sheet` segmented control, `2 / 5 answered` progress bar, Question jump chips (`1 ✓`, `2 ✓`, `3 •`...), and Question 2 card with indigo-selected option. |
| 6 | `screenshots/06_quiz_submitted_score.png` | Click **Submit Quiz**, then click **Submit anyway** inside the `Confirm Partial Submission` banner. | Score ring SVG + KPI Bento grid (`Student`, `Correct`, `Incorrect`, `Unanswered`), mastery tier pill (`Needs Revision` / `Proficient` / `Mastery`), accuracy bar, `Download review report (.md)`, `Retake quiz`, `Open in History`, and color-coded question review cards. |
| 7 | `screenshots/07_review_incorrect_only.png` | On the Results screen above, click **Incorrect only** on the filter control (`All questions` / `Incorrect only`). | Filtered breakdown showing only missed (`✕ Incorrect`) and blank (`• Unanswered`) items with selected option vs correct option and educational explanation. |
| 8 | `screenshots/08_history_review.png` | Click **Open in History** (or select **History & Review** in the sidebar). Pick an attempt from `Attempts Ledger` or `Inspect Attempt` selectbox. | Top KPI bento row (`Total Attempts`, `Average Score %`, `Best Subject`, `Quizzes Created`), Subject/Student filters (`All subjects`, `All students`), `Attempts Ledger` table, and selected attempt's full review breakdown. |
| 9 | `screenshots/02_database_tables_created.png` | Select **Database & Validation Lab** in the sidebar. Expand **Schema Overview (5 Tables, Columns, PK / FK / CHECK & Indexes)** or inspect **Live Table Preview** (`quizzes`). | 3 status cards (`Connection Status`, `File Size`, `Last Modified`), 5-table row counts (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`), FK/CHECK schema notes, FK indexes (`idx_questions_quiz_id`, `idx_attempts_quiz_id`, `idx_attempt_answers_attempt_id`), and live table rows. |
| 10 | `screenshots/09b_pydantic_failure_lab.png` | Scroll down in **Database & Validation Lab** to **Validation & Parser Lab** → **Validation Lab (Pydantic v2)**, pick `Invalid correct_option "E"` (or `Duplicate options`), and click **Run validation test**. | `FAILED AS EXPECTED` and violation-count pills alongside the error table showing `field_path`, `message`, and `offending_value`. |
