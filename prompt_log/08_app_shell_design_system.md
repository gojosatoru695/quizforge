Now implement the app shell and design system approved in docs/UI_UX_BLUEPRINT.md. Read docs/ASSESSMENT.md, AGENTS.md and docs/UI_REBUILD_AUDIT.md first. Preserve all working business logic and existing database records.

BEFORE CODING
1. Run `python -m pip show streamlit` in the project's virtual environment and record the installed version.
2. Run the app and inspect the actual DOM using /browser if available. Identify the exact stable Streamlit data-testid hooks that exist in THIS installed version. Only verified hooks may be used in CSS.
3. Compare current CSS against `.streamlit/config.toml`. Remove duplicate/conflicting theme declarations rather than layering more overrides.
4. Save this full prompt to prompt_log/08_app_shell_design_system.md before making changes.

DESIGN TARGET
Build a confident, premium, low-noise “Obsidian Academic” shell. Think the clarity and hierarchy of Linear / Raycast / Vercel, adapted to an academic assessment product—not a pixel copy. Keep Streamlit as the UI framework.

1. APP SHELL AND NAVIGATION
- Keep `st.set_page_config(page_title="QuizForge AI", page_icon=..., layout="wide", initial_sidebar_state="expanded")` as the first Streamlit call.
- Use one primary navigation system: compact left sidebar workspace navigation. Remove the existing duplicate top segmented workspace navigation.
- Navigation destinations, in this order: Generate, Student Arena, History & Review, Database & Validation Lab.
- Use `st.session_state["workspace"]` and callbacks for navigation. Every nav action must work and show an unmistakable active state. Do not use st.tabs.
- Use stable, unique keys for every widget. Navigation callbacks must not mutate a widget's own state in an unsafe way.
- On narrow layouts, the sidebar may collapse using Streamlit's supported behaviour; the main workspace must remain usable.

2. SIDEBAR CONTENT
- A compact QuizForge AI brand block: small eyebrow “OBSIDIAN ACADEMIC”, product name and one-line description.
- A compact engine status component: LIVE LLM or MOCK MODE, with a short explanation. If no valid non-placeholder key exists, show Live mode disabled, not as an available but broken toggle.
- A small expander for setup guidance and demo controls. Do not permanently display a large API warning card.
- Remove the five large quick-fill preset buttons from the sidebar; these belong inside Generate.
- Remove redundant live KPI counters from the sidebar; metrics belong in History or the relevant workspace.
- Keep the sidebar quiet and short. It must not compete with the page content.

3. MAIN CANVAS
- Remove the oversized repeated hero/marketing panel from the top of each page.
- Each view should render a compact page header: workspace eyebrow, title, one concise description.
- Establish a consistent main content grid and alignment. Use available width without an unnecessarily narrow fixed central panel.
- Maintain consistent horizontal gutters and vertical spacing. Separate sections with whitespace and subtle dividers, not nested cards everywhere.
- Use one clear primary action in each main section. Secondary actions should be visually quieter.

4. DESIGN TOKENS AND TYPOGRAPHY
Use the project token values from the master rules exactly. Confirm `.streamlit/config.toml` supplies the dark theme, `#6366F1` primary, `#0B0F19` app background, `#111827` secondary surface, `#E5E7EB` text, Plus Jakarta Sans and JetBrains Mono.
- If the required Google Fonts configuration already works, retain it. Do not add duplicate font imports in multiple places.
- Plus Jakarta Sans: body, labels, headings and navigation.
- JetBrains Mono: IDs, code, schema data, compact technical metadata.
- Make secondary text readable; muted must not mean low-contrast.
- Use mint only for successful validation/correctness, amber for mock/warning states, rose for errors/incorrectness.

5. CSS AND HTML SAFETY
- Keep custom CSS short (target under 150 lines unless a verified need justifies more), additive and documented.
- Allowed visual treatments: faint radial indigo glow near top, subtle card border/hover, indigo gradient primary CTA, outlined secondary controls, visible keyboard focus rings, restrained progress styling, responsive stacking, reduced-motion support.
- Never set font-family on `*`.
- Never use guessed hashed class names or legacy selectors. Use only DOM-verified selectors/data-testid hooks. If a stable selector cannot be verified, do not style that element through brittle CSS.
- If HTML helpers are retained, return one flush-left string, escape dynamic content and render each complete element tree in one st.markdown call. Never split opening/closing HTML tags across calls.
- Prefer Streamlit containers for layout boundaries. Avoid JavaScript injection.

6. COMPONENT CONSISTENCY
Create or refine reusable helpers in styles.py for page header, KPI, status pill, alert, question card, review card and score ring if useful. Keep them presentational only; no DB, scoring or LLM logic in styles.py.
- Status types: live, mock, valid, info, warn, error.
- Question cards must not reveal correct answers by default.
- Correct/incorrect colours must also have text/icon labels; never rely on colour alone.
- Maintain clear disabled, loading, hover and focus states.

7. FIX THE SCREENSHOT-OBSERVED LAYOUT ISSUES
- Do not use four or five narrow KPI columns.
- Any KPI row has a minimum usable card width. Four KPIs should become a 2×2 grid when needed.
- Fix labels that wrap one word or one character per line. Shorten labels only when the meaning remains clear.
- Ensure the database table preview is contained and does not stretch the entire app horizontally.
- Do not solve congestion by making all text tiny.
- Ensure the main action and first useful content appear near the top of the page.

8. VERIFY THE SHELL
- Launch the app.
- Visit all four workspace destinations and verify the active nav state.
- Inspect at 1440×900, 1280×800 and 1024×768 if browser tooling supports resizing.
- Verify no duplicate top navigation remains, sidebar controls are compact, page width is used well, no labels break awkwardly, and there is no page-wide horizontal overflow.
- Run AppTest or existing smoke tests and relevant pytest tests.
- Save `evidence/dev/shell_1440.png`, `evidence/dev/shell_1280.png` and `evidence/dev/shell_1024.png` if actual screenshots are available. Do not fabricate these files.

Do not redesign the contents of Generate, Arena, History or Lab in depth yet. This prompt is for shell/navigation/design-system only.

FINAL REPORT
List files changed, installed Streamlit version, the verified DOM hooks/selectors used (or explicitly say none were needed), navigation behaviour, viewport sizes truly checked, test results, screenshots created and unresolved issues. Commit only after relevant tests pass, using the repository's required commit convention.
