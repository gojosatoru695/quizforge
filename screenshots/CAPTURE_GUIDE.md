# Screenshot & Live Browser QA Capture Guide

The automated Playwright browser walkthrough was interrupted by host user takeover (`[BROWSER_USER_TAKEOVER]`). Use this guide to capture the 10 required PNG screenshots directly into `screenshots/` and complete the two remaining manual browser checks (`QA-27` DevTools console cleanliness and `QA-28` ~1000px / ~1400px layout check).

## Prerequisites

1. Ensure the SQLite database is freshly seeded:
   ```powershell
   .\.venv\Scripts\python.exe seed_db.py --reset
   ```
2. Launch Streamlit (if not already running on port `8501`):
   ```powershell
   .\.venv\Scripts\streamlit.exe run app.py
   ```
3. Open `http://localhost:8501` in your browser at roughly **1400×900** viewport width and open **Developer Tools → Console** to confirm zero uncaught console errors during navigation.

---

## Required Screenshots (Exact Filenames in `screenshots/`)

| # | Output Filename | Exact Click-Path & Sample Inputs | What Must Be Visible |
| --- | --- | --- | --- |
| 1 | `screenshots/01_app_running.png` | Navigate to `http://localhost:8501` on Workspace 1 (**Generate**) with sidebar expanded (`1400px` wide). | Left Control Center sidebar (`QuizForge AI`, mode pill, 5 presets, live DB counters) + Studio onboarding Bento cards. |
| 2 | `screenshots/09a_input_validation_error.png` | In **Generate**, clear **Subject** (`""`), leave **Topic** non-empty (`Functions, Scope & Lists`), click **Generate Structured Quiz**. | Red inline `Invalid Quiz Parameters` alert showing `Subject: cannot be blank` with no traceback. |
| 3 | `screenshots/03_quiz_generated.png` | Click sidebar preset **Python Basics**, keep **Difficulty = Easy** and **Number of Questions = 5**, click **Generate Structured Quiz**. Also resize window briefly to **~1000px** to confirm `"Launch This Quiz ->"` and `"Export JSON"` labels do not truncate, then restore `~1400px`. | `MOCK MODE`, `Pydantic v2 Validated ✓`, latency, and `Saved · Quiz #id` pills + Engine Notice + styled MCQ cards (`A/B/C/D` monospace option pills) + full-width non-truncated action buttons. |
| 4 | `screenshots/04_structured_question_valid.png` | On the generated quiz above, toggle ON **Faculty Answer Key** and expand **Pydantic JSON & Validation Inspector**. | Highlighted mint correct answers on MCQ cards alongside/above the indented Pydantic JSON output (`st.code`) and schema inspector. |
| 5 | `screenshots/05_take_quiz_focus_mode.png` | Click **Launch This Quiz ->** (switches to **Student Arena** in **Focus Mode**). Select an option on Q1, click **Next ->** to Q2, and select an option on Q2. | Quiz selector, student name (`Aarav Sharma`), `Focus Mode` segmented control, `2 / 5 answered` progress bar, Question 2 card with indigo-highlighted option. |
| 6 | `screenshots/06_quiz_submitted_score.png` | Click **Submit Quiz**, then click **Submit Anyway** inside the `Confirm Partial Submission` banner. | **Assessment Results** header, Mastery tier pill, Score Ring SVG, KPI Bento cards (Score, Percentage, Correct, Incorrect, Unanswered), accuracy bar, and review cards. |
| 7 | `screenshots/07_review_incorrect_only.png` | In **Assessment Results**, click the **Incorrect Only** pill on the filter control (`All Questions` / `Incorrect Only`). | Filtered list showing only missed/unanswered questions with chosen vs correct answer comparison and educational explanations. |
| 8 | `screenshots/08_history_review.png` | Click **Open in History** (or select **History & Review** workspace). Click any attempt row (or pick it in the selector) to inspect. | Cohort KPI row (`Total Attempts`, `Average Score %`, `Best Subject`, `Quizzes Created`), `Attempts Ledger` dataframe, and selected attempt's full review breakdown. |
| 9 | `screenshots/02_database_tables_created.png` | Switch workspace to **Database & Validation Lab**. Scroll to show SQLite Database Overview + 5 table counts + **Schema Overview** expander open or **Live Table Preview** (`quizzes`). | `quiz_app.db` file KPI card, 5 table count cards (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`), foreign-key/CHECK schema notes, and table rows. |
| 10 | `screenshots/09b_pydantic_failure_lab.png` | Scroll down to **Validation Lab** → **Test Pydantic Validation Failure** tab, choose `correct_option "E"` (or `Duplicate options`), click **Test Pydantic Validation Failure**. | `FAILED AS EXPECTED` and violation-count status pills + DataFrame table showing `field_path`, `message`, and `offending_value`. |
