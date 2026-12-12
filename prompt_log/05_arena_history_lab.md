FIRST: save the full text of this message, verbatim, to `prompt_log/05_arena_history_lab.md`. Then read ARCHITECTURE.md; AGENTS.md rules apply; reuse the styles.py helpers (adjust them if needed).

TASK — Workspaces 2–4.

1. `views/arena.py` — Student Arena
   - Quiz selector (selectbox from get_all_quizzes: "#id · Subject · Topic · Difficulty · N Qs", preselecting the quiz launched from Generate) and Student Name (default "Aarav Sharma", 2–60 chars, validated).
   - View mode (st.segmented_control): "Focus Mode" (one question, Previous/Next, jump chips, progress bar) or "Exam Sheet" (all questions on one page).
   - Answers live in st.session_state["answers"][quiz_id][question_id], written by on_change callbacks; radios start unselected (index=None), show options as "A. text", and restore their selection from that dict — so answers survive Previous/Next, mode switches and reruns (Streamlit drops the state of widgets that are not rendered; that is the trap to avoid). Switching quizzes must never leak answers between quizzes.
   - Live tracker "4 / 5 answered" with a progress bar. Submit: if questions are unanswered show an inline confirmation ("2 unanswered — submit anyway or keep answering?"); guard against double submission.
   - Results after save_attempt: score ring, KPI cards (Score x/N, Percentage, Correct, Incorrect, Unanswered), mastery-tier pill, accuracy bar, a filter "All Questions / Incorrect Only", a render_review_card per question (your answer vs the correct answer, colour rail, explanation), and the buttons "Download Review Report (.md)", "Retake Quiz" (clears that quiz's answers) and "Open in History".

2. `views/history.py` — History & Review
   - KPI bento row from get_dashboard_stats(): Total Attempts, Average Score %, Best Subject, Quizzes Created.
   - Attempts table (st.dataframe with column config and single-row selection, or a selectbox if selection is unavailable) with subject and student filters. Selecting an attempt shows its full breakdown — every question, chosen option, correct option and explanation — with the same All / Incorrect-only filter and a download button.
   - Designed empty states (no attempts yet) with "Seed Sample Data" and "Take a quiz" actions.

3. `views/lab.py` — Database & Validation Lab
   - Database card: file path, size, last modified, row count per table; schema overview from get_schema_info() (columns, types, PK/FK/CHECK notes); an ER diagram of the five tables via st.graphviz_chart with a DOT string in theme colours (skip it if it would need a system Graphviz install); live table previews (selectbox over the five tables → st.dataframe).
   - Validation Lab: (a) "Test Pydantic Validation Failure" — a scenario selector (duplicate options, correct_option "E", only 4 questions, difficulty "Hard", missing explanation, empty topic) that feeds the malformed payload to QuizPayload.model_validate and shows the caught errors as a clean table (field path, message, offending value) with a "FAILED AS EXPECTED" badge; (b) "Parser Lab" — paste raw model output (code fences, trailing prose, …), run extract_json + validation, and show the validated payload or the friendly errors; include one-click sample inputs, one good and one broken.

4. Verify with the browser subagent (or AppTest): one full flow — generate → launch → answer 3 of 5 in Focus Mode → go back and confirm the selections persisted → switch to Exam Sheet → submit with the unanswered confirmation → results → Incorrect Only → open in History → download. Check that exactly one attempt and the right attempt_answers rows were saved and that the percentage is right. Also check: every workspace on an empty database, a topic of <script>alert(1)</script> rendering as inert text, and no answer leakage when switching quizzes.
Commit: `feat(ui): student arena, results, history, database and validation lab`.

REPORT BACK: the flow you tested, the bugs found and fixed, and anything still open.
