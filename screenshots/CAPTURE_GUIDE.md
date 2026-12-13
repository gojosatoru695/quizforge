# Screenshot & Live Browser QA Capture Guide

All **13 submission PNG screenshots** are captured under `screenshots/` via headless Chrome (`1440×900`, plus responsive `1000×800` viewport checks confirming `overflow=False` and zero DevTools Console or page errors). Use the click-path guide below if you want to reproduce or re-capture individual screens interactively against `http://localhost:8501`.

## Prerequisites (Windows PowerShell)

1. Optional fresh demo seed (`seed_db.py` is idempotent and preserves existing records; pass `--reset --yes` only if rebuilding sample records cleanly):
   ```powershell
   .\.venv\Scripts\python.exe seed_db.py
   ```
2. Launch Streamlit on port `8501`:
   ```powershell
   .\.venv\Scripts\streamlit.exe run app.py
   ```
3. Open `http://localhost:8501` in Edge/Chrome at **1440×900** (and verify **1000×800** cleanly without clipped buttons or horizontal overflow), with **DevTools → Console** open.

---

## Required Submission Screenshots (`screenshots/`)

| # | Output Filename | Exact Click-Path & Demo Inputs | What Must Be Visible |
| :--- | :--- | :--- | :--- |
| 1 | `screenshots/01_app_running.png` | Load `http://localhost:8501` (**Welcome to QuizForge AI** entry gate), then click **Enter Faculty Workspace** (`1440×900`). | Role Selection Gate or clean Obsidian Academic Faculty sidebar (`Dr. Ananya Rao`, 9 workspaces, Engine card) + main workspace. |
| 2 | `screenshots/02_database_tables_created.png` | Open **Faculty Portal → Database & Validation Lab**. Expand **Schema Overview** and **Extended Platform Tables & FTS5 Status**. | Status cards, 5 mandatory core tables + 19 supplementary tables + `FTS5` status, ER diagram, and live table preview. |
| 3 | `screenshots/03a_course_brain_galaxy.png` | Open **Course Brain → Course Materials**, ingest a PDF/notes file + import a Question Bank CSV, then open **Knowledge Galaxy**. | Ingestion report + SHA-256 hash/locators, interactive Plotly Galaxy, Coverage Heatmap, Untested Zones, and `Fill This Gap`. |
| 4 | `screenshots/03b_receipts_and_audit.png` | Click **Review Receipts & Approve Draft →** (or **Create Quiz → Receipts & Approval**). | Highlighted verbatim quote (`<mark>`), generator/auditor metadata, 10-dimension rubric, `Edit & Approve`, and `Publish Approved Quiz →`. |
| 5 | `screenshots/03_quiz_generated.png` | In **Create Quiz → AI Quiz Generator**, select **Python Basics**, `Easy`, `5 Qs`, generate & publish (`QF-xxxxx`). | Status pills (`MOCK MODE`, `Pydantic v2 Validated ✓`, `QF-xxxxx`), Launch Student Preview, JSON export, crisp `A/B/C/D` cards. |
| 6 | `screenshots/04_structured_question_valid.png` | Toggle ON **Faculty answer key** and expand **Pydantic JSON & Validation Inspector**. | Mint-highlighted answer choices + `Faculty Rationale` alongside validated JSON schema drawer. |
| 7 | `screenshots/05_take_quiz_focus_mode.png` | Click **Switch Portal → Enter Student Workspace → My Assessments** (`QF-xxxxx`) -> **Begin Quiz**, open **Hint Rung 1**, select Confidence, check **Exam Sheet** switch (`1000px` & `1440px`). | Student sidebar, progress bar (`N / 5 answered`), Focus chips, 3-rung Hint Ladder card + partial-credit schedule, zero pre-submit answers. |
| 8 | `screenshots/06_quiz_submitted_score.png` | Submit quiz (confirm partial submission if unanswered) -> click **Explain my mistake** on a wrong answer. | SVG score ring, **Raw Score** vs **Hint-Adjusted Score**, cited Course Brain RAG explanation (`Chunk #`), and retake/report actions. |
| 9 | `screenshots/07_review_incorrect_only.png` | On **My Results**, switch filter to **Incorrect only**. | Only missed/unanswered cards showing verified distractor misconception labels, selected vs correct choices, and explanations. |
| 10 | `screenshots/08_history_review.png` | Open **Faculty Portal → Results & Analytics** and **Misconception Radar**. | Cohort filters, `Incorrect-Question Analysis`, aggregate radar hotspots, `MIN SAMPLE >= 5` warning when small, `.md`/`.csv` exports. |
| 11 | `screenshots/08b_adaptive_and_bank_health.png` | Open **Student → Adaptive Practice** (1+ step + Daily 5 summary) and **Faculty → Question Bank → Bank Health & Self-Healing**. | Adaptive Compass HUD + next-question rationale alongside Faculty side-by-side non-destructive repair clone drawer. |
| 12 | `screenshots/09a_input_validation_error.png` & `09b_pydantic_failure_lab.png` | Trigger blank-Subject guard in **Create Quiz**, and run `Invalid correct_option "E"` in **Database & Validation Lab**. | Friendly inline `Invalid Quiz Parameters` error + `FAILED AS EXPECTED` Pydantic fault table (0 tracebacks, 0 corrupt DB writes). |
