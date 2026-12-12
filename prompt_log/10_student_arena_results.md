Now finish Workspace 2 — Student Arena — and its scoring/result flow. Read docs/ASSESSMENT.md, AGENTS.md, docs/UI_UX_BLUEPRINT.md and the current schemas.py, scoring.py, db.py and views/arena.py. Reuse existing working logic. Do not duplicate scoring or database behaviour inside the UI.

SAVE THIS PROMPT VERBATIM to prompt_log/10_student_arena_results.md before implementation.

A. ARENA START STATE
- Page title: “Student Arena”. One-sentence description: “Attempt a saved quiz and review your performance.”
- Show a deliberate start panel with saved quiz selector, fictional student name, and view mode.
- Quiz options must include quiz ID, subject, topic, difficulty and question count in a readable layout. Avoid one giant unbroken label.
- If launched from Generate, preselect that exact quiz ID.
- Default student name: Aarav Sharma. It remains editable and is validated (2–60 characters, nonblank). Clearly state sample names are fictional.
- If no quizzes exist, show a genuine empty state with a working “Go to Generate” action and, where appropriate, “Load sample data”. Do not show a broken selector.

B. QUIZ START AND LAYOUT
After the student chooses a quiz and selects “Begin quiz”:
- Show quiz subject/topic, difficulty, number of questions, student name and a compact progress indicator.
- Offer two modes:
  1. Focus Mode: one question at a time, Previous, Next, question-jump controls and progress.
  2. Exam Sheet: all questions visible in a readable vertical sequence.
- Switching modes must not lose answers.
- Question options start unselected unless that question already has a saved in-session answer.
- Show progress such as “3 / 5 answered”; update immediately after every selection.
- Do not reveal correct answers or explanations before submission.

C. STATE MANAGEMENT — CRITICAL
Streamlit may discard widget state for widgets that are not rendered. Avoid that trap.
- Store answers in `st.session_state["answers"][quiz_id][question_id]` (or a clearly equivalent nested structure).
- Use callbacks to update the nested answer map.
- Restore selected radio values from the answer map when rendering a question again.
- Never rely only on widget state.
- Switching to another quiz must not leak answers from the previous quiz.
- Changing Focus/Exam mode must preserve all selections.
- Previous/Next and jump navigation must preserve all selections.
- Retake clears only the selected quiz's answers and current result state; it must not delete the saved quiz or previous attempt.
- Navigation away and back must preserve an in-progress attempt unless the user explicitly abandons it.

D. SUBMISSION AND DUPLICATE-PROTECTION
- When the student presses Submit, count unanswered questions.
- If unanswered > 0, show a clear confirmation with the exact count and two actions: “Continue answering” and “Submit anyway”. Do not submit on the first click in this case.
- Prevent double submission using a session-state submission guard and/or idempotency approach. Double click or rerun must not create duplicate attempt rows.
- Validate student name and quiz ID before persistence.
- Call db.save_attempt(...) once; scoring is computed by scoring.py, not in the UI.
- Save selected answers for every question, including NULL for unanswered, with the corresponding correctness flag. Ensure unanswered is counted correctly.
- If persistence fails, show a friendly message and do not present a false success state.

E. SCORING AND RESULT DASHBOARD
Use the pure function `scoring.evaluate(questions, answers)` or its existing equivalent.
Required values:
- score / total questions;
- percentage rounded to one decimal;
- correct count;
- incorrect count;
- unanswered count;
- tier: Mastery ≥85%, Proficient ≥65%, Needs Revision <65%.
- zero-question edge case returns 0% safely, even if the UI normally disallows empty quizzes.

Results should be polished but not cluttered:
- A clear score headline (for example, “4 / 5 correct”).
- One prominent percentage/score visual, such as a restrained score ring or progress treatment.
- Up to three KPI cards in one row; use a 2×2 layout for four or more metrics depending on width.
- Mastery badge with text.
- Correct/incorrect/unanswered counts.
- Do not use celebratory effects that are excessive or block the result.

F. QUESTION-BY-QUESTION REVIEW
- Filter control: “All questions” / “Incorrect only”. It must filter actual review rows.
- For every question display question text, selected answer (or “Not answered”), correct answer, correctness state and explanation.
- Distinguish unanswered from incorrect.
- A correct answer must be labelled “Correct”; wrong answer “Incorrect”; blank answer “Unanswered”. Do not rely only on red/green styling.
- “Download review report (.md)” exports the actual saved attempt, score, percentage, unanswered count and detailed review.
- “Retake quiz” starts a fresh attempt after clearing only that quiz's current answers.
- “Open in History” moves to History & Review and preselects the exact saved attempt ID.

G. TESTS AND END-TO-END FLOW
Test this exact scenario:
1. Launch a newly generated 5-question quiz from Generate.
2. Confirm it is preselected in Arena.
3. Start as Aarav Sharma.
4. Answer 3 of 5 in Focus Mode.
5. Navigate Previous/Next and verify answers remain selected.
6. Navigate to another workspace and return; verify in-progress answers persist.
7. Switch to Exam Sheet and verify the same three answers remain.
8. Submit; verify the “2 unanswered” confirmation.
9. Choose “Submit anyway”.
10. Verify exactly one attempt row and five attempt_answers rows were stored, with two NULL selections and accurate correctness flags.
11. Verify percentage, counts and tier against an independent expected calculation.
12. Open Incorrect Only, then All Questions, and verify the correct rows are displayed.
13. Download the report and verify its content.
14. Open the saved attempt in History.
15. Retake and verify the old attempt remains unchanged.
16. Switch quiz IDs and verify no answer leakage.

Run tests and browser/AppTest verification. Do not state visual browser testing passed if only AppTest ran.

FINAL REPORT
List the exact end-to-end flow performed, answer-persistence behaviour, DB rows verified, score calculation, tests passed/failed, and any unresolved issue. Commit only when the relevant tests pass.
