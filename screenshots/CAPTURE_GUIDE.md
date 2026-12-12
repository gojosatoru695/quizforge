# Screenshot & Live Browser QA Capture Guide

Browser automation was not run against the updated Dual-Portal build after host browser takeover controls. Use this exact click-path guide to capture the 10 submission PNGs into `screenshots/` and inspect live browser DevTools Console + responsive viewports (`~1000px`, `1280x800`, and `1440x900`).

## Prerequisites (Windows PowerShell)

1. Optional fresh demo seed (note: existing `quiz_app.db` records work directly; only use `--reset` if resetting sample records):
   ```powershell
   .\.venv\Scripts\python.exe seed_db.py
   ```
2. Launch Streamlit on port `8501`:
   ```powershell
   .\.venv\Scripts\streamlit.exe run app.py
   ```
3. Open `http://localhost:8501` in Edge/Chrome at **1440×900**, open **Developer Tools → Console**, and confirm zero uncaught console errors across Role Gate, Faculty Portal, and Student Portal.

---

## Required Screenshots (Exact Filenames in `screenshots/`)

| # | Output Filename | Exact Click-Path & Sample Inputs | What Must Be Visible |
| :--- | :--- | :--- | :--- |
| 1 | `screenshots/01_app_running.png` | Load `http://localhost:8501` -> view **Welcome to QuizForge AI** entry gate, OR click **Enter Faculty Workspace** (`Create Quiz` visible at `1440x900`). | Role Gate / compact Faculty sidebar (`OBSIDIAN ACADEMIC`, 7 Faculty sections, `Dr. Ananya Rao`, `Switch Portal`) + **Create a quiz** studio. |
| 2 | `screenshots/09a_input_validation_error.png` | In **Faculty Portal → Create Quiz → AI Quiz Generator**, clear **Subject** (`""`), keep **Topic / Lecture Module** filled (`Functions, Scope & Lists`), and click **Generate AI Quiz Draft**. | Red inline `Invalid Quiz Parameters` alert displaying `Subject: cannot be blank` with zero traceback and zero DB writes. |
| 3 | `screenshots/03_quiz_generated.png` | Click preset **Python Basics**, keep **Difficulty = Easy** and **Questions = 5**, click **Generate AI Quiz Draft**, review draft, and click **Publish Quiz to Library**. Briefly check `~1000px` and `1280x800` responsiveness before restoring `1440x900`. | Metadata pills (`MOCK MODE (Demo-Safe)`, `Pydantic v2 Validated ✓`, latency ms, Join Code `QF-xxxxx`, Quiz ID), Preview toggle, **Launch Student Preview**, **Export JSON**, and crisp `A/B/C/D` MCQ cards. |
| 4 | `screenshots/04_structured_question_valid.png` | On **Faculty → Create Quiz** right after publishing/drafting, toggle ON **Faculty answer key** and expand **Pydantic JSON & Validation Inspector**. | Mint-highlighted correct answers + `Faculty Rationale` alongside the expanded Pydantic KPI grid, indented JSON, and schema explorer. |
| 5 | `screenshots/05_take_quiz_focus_mode.png` | Click **Switch Portal** -> **Enter Student Workspace** -> **My Assessments** -> enter published `QF-xxxxx` join code -> **Load Quiz by Code** -> **Begin Quiz Now** -> verify **Focus Mode**, answer Q1 & **Next →** Q2 & select option. | Student-only sidebar (`Home`, `Discover Quizzes`, `My Assessments`, `My Results`, `Attempt History`, `My Progress`, `Aarav Sharma` profile), zero Faculty tools, `2 / 5 answered` progress bar, jump chips, and indigo option card. |
| 6 | `screenshots/06_quiz_submitted_score.png` | Click **Submit Quiz**, then **Submit anyway** inside **Confirm Partial Submission**. | Student **My Results** SVG score ring, KPI grid (`Student`, `Correct`, `Incorrect`, `Unanswered`), mastery tier pill, accuracy bar, `Download review report (.md)`, `Retake quiz`, and color-coded review cards. |
| 7 | `screenshots/07_review_incorrect_only.png` | On the Student Results screen above, switch filter to **Incorrect only**. | Only missed (`✕ Incorrect`) and blank (`• Unanswered`) questions displayed with selected vs correct options and explanations. |
| 8 | `screenshots/08_history_review.png` | Click **Switch Portal** -> **Enter Faculty Workspace** -> **Results & Analytics**. | Cohort KPIs, 4 filters (`Student`, `Subject`, `Quiz`, `Difficulty`), `Subject & Quiz Breakdown`, `Incorrect-Question Analysis`, Attempts Ledger, and detailed Question Review (`quiz_code`, subject, topic, difficulty pills). |
| 9 | `screenshots/02_database_tables_created.png` | In **Faculty Portal → Database & Validation Lab**, expand **Schema Overview (5 Tables, Columns, PK / FK / CHECK & Indexes)** or view **Live Table Preview**. | 3 status cards (`Connection Status`, `File Size`, `Last Modified`), 5-table counts (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`), FK/CHECK constraints, indexes, and table rows. |
| 10 | `screenshots/09b_pydantic_failure_lab.png` | Scroll down in **Faculty → Database & Validation Lab → Validation Lab (Pydantic v2)**, choose `Invalid correct_option "E"` (or `Duplicate options`), and click **Run validation test**. | `FAILED AS EXPECTED` and violation-count pills alongside the error table showing `field_path`, `message`, and `offending_value`. |
