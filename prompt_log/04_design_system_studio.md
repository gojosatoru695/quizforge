FIRST: save the full text of this message, verbatim, to `prompt_log/04_design_system_studio.md`. Then read ARCHITECTURE.md; AGENTS.md rules (especially the Streamlit UI rules) apply.

TASK — the design system, the app shell and Workspace 1 (Generate). It must look like a flagship EdTech SaaS (Linear / Vercel / Raycast polish), not a stock Streamlit form. Design name: "Obsidian Academic".

0. Before writing UI code: run `pip show streamlit`, start the app, inspect the real DOM with the browser subagent (/browser), and note which data-testid hooks exist in this version. Only those may appear in CSS.

1. Theme: `.streamlit/config.toml` already defines the dark theme, indigo primary colour and Google Fonts. Confirm that it applies: no white header, no light sidebar, no red buttons, fonts visibly Plus Jakarta Sans / JetBrains Mono.

2. `styles.py`
   - inject_css(): ONE short block (under ~150 lines), additive polish only, built on CSS variables (--bg #0B0F19, --surface #111827, --border rgba(255,255,255,.08), --indigo #6366F1, --mint #10B981, --amber #F59E0B, --rose #F43F5E, --muted #94A3B8): a faint radial indigo glow at the top; st.container(border=True) styled as bento cards (14px radius, hover lift + indigo border glow); primary buttons with an indigo→#4F46E5 gradient and hover lift; secondary and download buttons outlined with readable text; slim animated progress bar; visible focus rings; respect prefers-reduced-motion. Never set font-family on `*`.
   - HTML helpers (rules in AGENTS.md): render_hero(); render_kpi_card(label, value, hint, accent); render_status_pill(text, kind) with kinds live / mock / valid / info / warn / error; render_alert(kind, title, body); render_question_card(index, total, q, difficulty, show_answer=False); render_review_card(index, q, chosen, correct_option); render_score_ring(percentage, tier) as inline SVG. Option rows are flex: a fixed-width monospace A/B/C/D badge + the text, 12px gap, inside a bordered option card; with show_answer the correct option gets a mint tint. Dynamic text is html.escape()d first, then `inline code` spans become <code> with monospace styling.

3. `app.py` stays thin: st.set_page_config(page_title="QuizForge AI", page_icon=<an emoji>, layout="wide", initial_sidebar_state="expanded") as the first Streamlit call → init_db() → inject_css() → session-state defaults → sidebar → navigation → views/<workspace>.render().
   - Navigation: st.segmented_control (treat None as "keep the previous value") bound to st.session_state["workspace"] with the options "Generate", "Student Arena", "History & Review", "Database & Validation Lab". Programmatic switching happens only inside on_click callbacks.
   - Sidebar "Control Center": brand "QuizForge AI — Faculty & Student Assessment Studio" (readable on dark); an engine card with a status pill and a toggle between Live LLM (enabled only when an API key exists) and Mock Mode (Demo-Safe), plus a banner explaining the active mode and how to enable Live; five preset buttons (Python Basics, SQL Fundamentals, Data Structures, Operating Systems, LLM Fundamentals) that fill the subject and a matching sample topic through callbacks (e.g. "Processes, Deadlocks & Virtual Memory"); three live counters (Quizzes, Questions, Attempts); a "Seed Sample Data" button that calls seed_database() and shows a toast.
   - Give every widget a stable key (subject, topic, difficulty, num_questions, generate_btn, …) so AppTest can drive the app later.

4. `views/studio.py` — Workspace 1
   - Input card (st.container(border=True)): Subject, Topic, Difficulty (st.segmented_control Easy / Medium), Questions slider 5–10. Validate with QuizRequest and show friendly inline alerts (blank, too short, symbols-only, too long); never call the engine while the input is invalid.
   - "Generate Structured Quiz": spinner → generate_quiz → save_quiz (with the generation meta) → keep the result in session state. On QuizGenerationError show an alert with a "Switch to Mock Mode and retry" button.
   - Result: pills (mode, "Pydantic v2 Validated ✓", latency, "Saved · Quiz #id"); the engine's notice as an info alert; a "Faculty Answer Key" toggle (answers hidden by default); question cards; an expander "Pydantic JSON & Validation Inspector" (validated JSON via st.code, the QuizPayload JSON-schema, attempts and repaired flags); an action row with "Launch This Quiz →" (callback sets the active quiz and switches workspace) and "Export JSON" (download). No label may truncate at a ~1000px viewport.
   - A designed empty state before the first generation.

5. Verify with the browser subagent (or AppTest if it is unavailable): generate Python Basics / Easy with 5 questions, and Operating Systems / Medium with topic "Deadlocks" (questions must be topic-relevant, the notice visible, the inspector JSON present); a blank subject shows an inline error and writes nothing to the DB. Keep dev screenshots in `evidence/dev/`.
Commit: `feat(ui): obsidian academic design system, app shell, generate studio`.

REPORT BACK: what you built, the Streamlit version and any version-specific selectors used, and the verification results.
