Now finish Workspace 1 — Generate / Faculty Quiz Studio — using the approved app shell and docs/UI_UX_BLUEPRINT.md. Read the assessment, AGENTS.md and current modules first. Reuse existing valid business logic; repair it only where the audit shows a real gap.

SAVE THIS PROMPT VERBATIM to prompt_log/09_generate_studio.md before implementation.

A. FACULTY EXPERIENCE AND LAYOUT
Page title: “Create a quiz”. Description: “Build a structured, validated quiz for classroom revision.” Keep the heading compact; do not add a giant hero panel.

The first screen should communicate three things: what the faculty member needs to enter, which engine is active, and what will happen when Generate is pressed.

1. Arrange a balanced input section with enough width for Subject and Topic. Difficulty and question count should be clear and never squeezed into tiny columns.
2. Provide five compact preset chips/cards inside this workspace:
   - Python Basics → sample topic “Functions, Scope & Lists”
   - SQL Fundamentals → “Joins, Aggregates & Constraints”
   - Data Structures → “Heaps, Hashing & Graph Traversal”
   - Operating Systems → “Processes, Deadlocks & Virtual Memory”
   - LLM Fundamentals → “Attention, RAG & Structured Output”
   Selecting a preset fills subject and suggested topic; both remain editable.
3. Subject input: 2–60 characters, stripped and whitespace-normalised, at least two letters, no control characters.
4. Topic input: 2–100 characters, stripped and whitespace-normalised, at least two letters, no control characters.
5. Difficulty is exactly Easy or Medium.
6. Question count is 5–10, default 5.
7. Validate through QuizRequest before calling any LLM/mock engine or writing to SQLite. Show friendly inline field errors. Blank, whitespace, symbols-only and oversized values must fail cleanly and write nothing.
8. Stable widget keys are mandatory. Preset callbacks must not overwrite user edits except when the user explicitly selects a preset.

B. ENGINE MODE EXPERIENCE
- Show a small, persistent status pill: MOCK MODE (Demo-Safe) or LIVE LLM.
- If no valid API key is configured, Mock Mode is active and clearly labelled. Explain where `.env` should be configured without revealing any secret value.
- If a key exists, allow the user to choose Live or Mock mode. Never silently fall back without showing the active mode and reason.
- Do not display the API key or any part of it.
- Live LLM errors should be human-readable and should offer a working “Switch to Mock Mode and retry” action where appropriate.

C. GENERATION BEHAVIOUR
Use the existing `generate_quiz(request, force_mock=False, seed=None)` service or its current equivalent. Do not put generation logic in the Streamlit view.

For LIVE LLM mode:
- Use the OpenAI SDK with `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, timeout and safe error mapping from config.
- Prefer JSON mode via `response_format={"type":"json_object"}`. If endpoint rejects JSON mode, transparently retry once without that parameter.
- Extract the outermost JSON object and strip accidental markdown fences/prose safely.
- Validate with Pydantic v2.
- Make exactly one repair attempt when output is malformed or schema-invalid; include validation errors in the repair prompt.
- If repair fails, raise a friendly QuizGenerationError. Never display raw credentials or unredacted SDK tracebacks.
- Force returned subject/topic/difficulty to the validated request values. Number of questions must equal the requested count: trim extras; too few is a validation failure.

For MOCK MODE:
- Keep it deterministic when a seed is supplied.
- Use curated, academically accurate question banks for Python Basics, SQL Fundamentals, Data Structures, Operating Systems and LLM Fundamentals.
- Detailed project target: at least 12 validated questions per difficulty (Easy and Medium) in each subject bank. Validate every item, remove duplicates and keep answer letters reasonably balanced.
- Choose topic-relevant questions first using tags/keywords and light stemming. For Operating Systems / “Deadlocks”, deadlock-tagged questions must rank first.
- Shuffle options using a seeded RNG and correctly remap `correct_option` to the shuffled answer text.
- For an unknown subject, use a template-based fallback with at least 10 valid templates per difficulty. Clearly tell the user when generic template questions are being used; do not pretend they are curated or live-generated.
- The generated question count must match the requested count exactly.

D. RESULT PRESENTATION
On success, show a concise metadata strip containing:
- MOCK MODE or LIVE LLM;
- Pydantic v2 validated status;
- latency;
- saved quiz ID;
- model name only when safe and available.
Do not place five narrow badges across the screen. Allow wrapping naturally.

Question results:
- Display clear numbered question cards with four readable options.
- Hide the correct answer and explanation by default.
- Add a “Faculty answer key” reveal control that reveals correct option and explanation for faculty review.
- Never use ambiguous colour alone: label correct answer explicitly.
- Keep the cards consistent and readable; avoid deep nested borders.

Add a collapsible “Pydantic JSON & Validation Inspector” showing:
- validated QuizPayload JSON;
- the Pydantic JSON schema;
- validation status;
- number of LLM attempts;
- whether repair occurred;
- engine mode and latency;
- a short warning that raw model output is untrusted and the displayed payload is the validated object.
Do not expose secrets or unsafe raw HTML.

E. ACTIONS AND WORKFLOW HAND-OFF
- Primary CTA: “Launch this quiz” — navigate to Student Arena and preselect exactly the saved quiz ID.
- Secondary CTA: “Export JSON” — download the validated quiz payload with a meaningful filename.
- If export or launch is visible, it must work.
- Persist the generated quiz once through the database service. Refreshing or rerunning the page must not save duplicate quizzes.
- Before any generation, show a polished empty state explaining the steps and linking visually to the input area; do not invent generated content.

F. TESTS
Add/update tests for:
- valid Python Basics / Easy / 5;
- Operating Systems / Medium / “Deadlocks” topic relevance and notice;
- all five subjects × Easy/Medium × counts 5, 7 and 10;
- preset values are editable after selection;
- blank subject and topic show inline errors and do not write to DB;
- symbols-only, oversized and control-character input is rejected;
- answer key hidden by default and reveal works;
- JSON export contains the validated request and correct number of questions;
- launch action passes the saved quiz ID to Student Arena;
- malformed LLM output repair happens exactly once;
- API key is never exposed in errors or logs;
- unknown subject fallback is labelled.

Use AppTest and browser verification where available. Run relevant pytest tests after each major change.

FINAL REPORT
Describe the Generate workflow implemented, exact mock-bank counts, live/mock behaviour, tests run and actual results, screenshots created and unresolved issues. Do not claim LLM behaviour was tested against a real provider if only a fake client was used.
