FIRST: save the full text of this message, verbatim, to `prompt_log/01_requirement_analysis.md` (create the folder). Then continue.

ROLE
You are a Principal Full-Stack AI Engineer and UI/UX systems architect. We are building "QuizForge AI": an AI-powered quiz generator for university faculty and undergraduates, delivered as an assessed, AI-assisted software engineering project. The source of truth is `docs/ASSESSMENT.md` — read all of it before anything else; if it is missing or empty, stop and tell me. My OS is Windows: every command you run or document must work in PowerShell (no `&&`).

TASK — analysis and foundations only. Write no application code yet.

1. `ARCHITECTURE.md`
   a. Traceability matrix built from docs/ASSESSMENT.md: every functional, database, tech-stack, documentation, screenshot and evaluation-criteria item → implementing module → proving test → evidence file. Nothing in the assessment may be missing.
   b. Assumptions and scope limits (single user, no auth, fictional student data only, LLM output is untrusted input).
   c. Mermaid architecture + data-flow diagram: input → QuizRequest validation → LLM or Mock engine → JSON extraction → Pydantic validation → SQLite → UI → scoring → attempts.
   d. Error-handling matrix: for each failure (invalid input, missing/invalid API key, timeout/rate limit, malformed JSON, schema violation, empty DB, DB error) what the user sees and what gets logged.
   e. Module plan (exact names in step 5), the five tables (quizzes, questions, attempts, attempt_answers, generation_logs) and the design tokens of the "Obsidian Academic" UI.

2. `AGENTS.md` at the repo root (plain Markdown, no frontmatter; it is loaded into every conversation, so keep it under ~60 lines) containing these project rules:
   - Stack (mandatory): Python 3.10+, Streamlit (latest stable, >=1.50), SQLite file `quiz_app.db`, Pydantic v2, python-dotenv, openai SDK (any OpenAI-compatible endpoint), pytest, venv `.venv`, Git. No other web frameworks.
   - Security: no secrets in code, logs, UI or git; env vars only; all SQL parameterised; all user/LLM text html-escaped before it reaches markup.
   - Code: the UI contains no business logic (it lives in schemas, llm_service, mock_bank, scoring, db); small typed functions with docstrings; comments explain WHY. I must be able to explain every line in a viva.
   - Streamlit UI rules (a first attempt failed on these): theme (colours, fonts, sidebar) lives in `.streamlit/config.toml`; custom CSS is short, additive polish, and every selector is verified in the live DOM of the installed version — never guess hashed `st-emotion-cache` or legacy class names; HTML helpers return ONE flush-left string with no blank lines, escape dynamic text, and render through a single st.markdown(unsafe_allow_html=True); never open a <div> in one st.markdown call and close it in another — wrap widgets with st.container(border=True) or st.container(key=...); never set font-family on `*` (it breaks the icon font); navigation = st.session_state + on_click callbacks, not st.tabs; quiz answers live in st.session_state, not only in widget state.
   - Verification: after every task run the relevant tests, run the app and check it with the browser subagent (/browser) if available, fix failures at the root cause, and end with a report: what changed, how it was verified, what is unresolved.
   - Git: one commit per completed prompt, message `type(scope): summary`; never commit .env, .venv or runtime databases.

3. Create `.gitignore` (.env, .venv/, venv/, __pycache__/, *.pyc, .pytest_cache/, quiz_app.db, *.db-journal, .DS_Store); `.env.example` (LLM_API_KEY=, LLM_BASE_URL=https://api.openai.com/v1, LLM_MODEL=gpt-4o-mini, plus commented examples for Gemini's OpenAI-compatible endpoint, Groq and OpenRouter — no real keys); `requirements.txt` (streamlit>=1.50, pydantic>=2.7, python-dotenv, openai>=1.40, pytest); and `.streamlit/config.toml` with exactly:

[theme]
base = "dark"
primaryColor = "#6366F1"
backgroundColor = "#0B0F19"
secondaryBackgroundColor = "#111827"
textColor = "#E5E7EB"
font = "'Plus Jakarta Sans':https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap"
codeFont = "'JetBrains Mono':https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&display=swap"

[client]
toolbarMode = "minimal"

4. Create `.venv`, install requirements, and verify with a one-line import check that prints the Streamlit version.
5. Create the folder skeleton with one-line docstring stubs only: app.py, config.py, schemas.py, llm_prompts.py, llm_service.py, mock_bank.py, data/mock_bank/, scoring.py, db.py, seed_db.py, styles.py, views/{__init__,studio,arena,history,lab}.py, tests/, prompt_log/, screenshots/.gitkeep, evidence/.gitkeep.
6. Run `git add -A`, then `git commit -m "chore: scaffold, architecture and project rules"` as two separate commands.

REPORT BACK: how many assessment requirements the matrix covers, the installed Streamlit version, and any ambiguity in the assessment you resolved and how.
