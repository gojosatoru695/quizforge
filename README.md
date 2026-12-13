# QuizForge AI — Faculty & Student Assessment Platform

An AI-powered university quiz authoring, delivery, grading, and analytics platform built with Python, Streamlit (`Obsidian Academic` dark UI), Pydantic v2, OpenAI-compatible LLM integration, and a normalized 5-table SQLite database (`quiz_app.db`).

QuizForge AI separates educator authoring/analytics from learner assessment workflows behind a **Role Selection Entry Screen** (`Demonstration Mode — Simulated Profiles`) with instant **Switch Portal** navigation while reading and writing the same underlying SQLite records.

---

## Key Capabilities

### Role Selection Entry (`views/role_gate.py`)
- Displays **Welcome to QuizForge AI** (*"One platform for creating, delivering and understanding assessments."*) with the `Demonstration Mode — Simulated Profiles` badge.
- Routes users into two independent sidebars and session contexts: **Faculty Portal** (`Enter Faculty Workspace`) or **Student Portal** (`Enter Student Workspace`).

### Faculty Portal (`views/faculty_portal.py` — 9 Workspaces)
1. **Overview (`views/faculty_catalog.py`):** Assessment metrics (`Active Quizzes`, `Total Questions`, `Student Attempts`, `Cohort Average`), most-attempted quizzes, lowest-accuracy topics, and one-click actions to create or review quizzes.
2. **Create Quiz (`views/faculty_builder.py` & `views/receipts.py`):** Four cohesive authoring & approval tabs:
   - **AI Quiz Generator:** Create `5`–`10` `Easy` or `Medium` MCQs from 5 quick-fill presets (**Python Basics**, **SQL Fundamentals**, **Data Structures**, **Operating Systems**, **LLM Fundamentals**) or any custom topic, inspect Pydantic v2 schemas/JSON live, edit any generated item in a structured review draft before saving, or reset cleanly.
   - **Course-Grounded (Receipts):** Retrieve supporting Course Brain chunks (whole course or selected source documents), specify optional **Bloom Level** and **Question Style**, inject up to 3 nearest non-duplicate approved bank items purely as **few-shot style examples**, verify every `evidence_quote` via normalized exact-substring matching (`exact_substring`), run a separate 10-dimension **Independent Question Auditor** with at most **1 controlled rewrite pass**, and save candidates into an explicit `draft` approval queue.
   - **Manual Quiz Builder:** Author custom MCQs question-by-question (`title/subject`, `topic`, optional `description`, `difficulty`) with add, edit, duplicate, move up/down reorder, delete, live student-style preview toggle, per-item Pydantic validation, and one-click publish generating deterministic join codes (`QF-00001`, `QF-00012`, …).
   - **Receipts & Approval (`views/receipts.py`):** Inspect highlighted verbatim source quotes directly inside chunk excerpts (`<mark>`), 10-dimension audit scores, provenance/receipt badges, **Approve**, **Edit & Approve** (immutable cloning on published/attempted questions), **Request Rewrite** (`repair_count <= 1`), **Reject**, **Exclude Rejected & Publish Approved**, and **Publish Approved Quiz** (strictly refusing unapproved or unverified items).
3. **Course Brain (`views/course_brain.py` + `services/`):**
   - **Course Materials:** Ingest `PDF` (PyMuPDF page-by-page), `DOCX` (paragraphs + tables), `PPTX` (slide-by-slide preserving slide numbers), `TXT`, `Markdown`, `CSV`, `JSON`, and `XLSX` (worksheet name + row ranges) with configurable upload limits (`COURSE_MAX_UPLOAD_MB`), SHA-256 deduplication, heading/page-aware overlapping chunking, hybrid **SQLite FTS5 + NumPy Vector** indexing, and `ON DELETE RESTRICT` evidence protection (archive safely without breaking published question citations).
   - **Question Bank Import:** Validate `.csv`, `.xlsx`, or `.json` rows independently via Pydantic (`BankImportRow`), accept valid rows cleanly into `quiz_workflow.status='bank'` containers, flag near-duplicates (`needs_review`) without silently merging, skip exact duplicates, download sample templates, or run optional Live-LLM candidate extraction over PDF chunks (`unapproved`).
   - **Knowledge Galaxy:** Interactive 2D Plotly constellation built via deterministic sign-locked NumPy PCA (or honest Metadata/FTS grid when no compatible vectors exist), showing Course Materials, Concepts, Approved vs Draft/AI Questions, Coverage Heatmap (`topic × difficulty`), Coverage Audit History, Near-Duplicate Clusters, and Untested Syllabus Zones with **Fill This Gap** (refuses cleanly when supporting evidence chunks are absent, and recovers gracefully to Mock Mode on LLM errors).
   - **Retrieval Inspector:** Inspect FTS5 + cosine + Reciprocal Rank Fusion (RRF) scores, returned locators, exact redacted context passed to the model, and validation verdicts.
4. **Question Bank & Self-Healing (`views/faculty_catalog.py` & `views/bank_health.py`):** Browse and filter all saved SQLite questions across quizzes & imported banks, copy items into Draft Builder, inspect threshold-gated empirical item health (`question_item_stats`), and review side-by-side non-destructive clone repair proposals without mutating historical attempts.
5. **My Quizzes (`views/faculty_catalog.py`):** Inspect published/draft/bank quizzes, publish reviewed drafts, copy join codes (`QF-xxxxx`), preview questions cleanly without SQL mutations, duplicate assessments, export quiz JSON, or safely delete quizzes (with 2-step confirmation cascade).
6. **Assignments & Sessions (`views/faculty_catalog.py`):** Manage published delivery metadata, join codes (`QF-xxxxx`), question counts, and observed submission counts.
7. **Results & Analytics (`views/history.py`):** Filter cohort submissions by Student, Subject, Quiz, or Difficulty; view `Subject & Quiz Breakdown` summaries, `Incorrect-Question Analysis` hotspots, aggregate Hint Ladder counts, complete question-by-question attempt reviews (`All questions` / `Incorrect only`), downloadable `.md` attempt reviews, and downloadable `.csv` analytics reports (`scoring.build_analytics_csv`).
8. **Misconception Radar (`views/radar.py`):** Cohort distractor misconception hotspots (`MISCONCEPTION_RADAR_MIN_SAMPLE=5`), seeded-vs-live filter, **Create Reteach Quiz** (reusing approved bank items first -> Receipts draft), and downloadable **Faculty Insight Report (.md)**.
9. **Database & Validation Lab (`views/lab.py`):** Faculty-only inspector showing live SQLite table row counts (`5` core + `19` extended platform tables & `FTS5` check), foreign-key/CHECK schemas, ER DOT graph, allowlisted table previews, 6 adversarial Pydantic failure scenarios, and the raw JSON `extract_json` Parser Lab.

### Student Portal (`views/student_portal.py` + `views/arena.py` + `views/adaptive_arena.py` — 8 Workspaces)
1. **Home:** Personal greeting (`Aarav Sharma` default + 5 simulated learner profiles), student-only KPIs, latest attempt card, recommended practice, and suggested revision topics.
2. **Discover Quizzes:** Search and filter published quizzes, browse subject categories, inspect metadata cleanly without revealing answers or rationales, or enter via join code.
3. **Adaptive Practice (`views/adaptive_arena.py`):** Opt-in Elo/Rasch-inspired adaptive practice selecting unretired published/approved items without repeats, showing mastery band, plain-language next-question selection rationale, Mastery Path micro-lessons, and auto-scheduled Daily 5 follow-ups.
4. **Daily 5 (`views/adaptive_arena.py`):** Spaced-repetition review queue surfacing strictly due scheduled items (`0` synthetic fillers when none due).
5. **My Assessments:** Timed-free **Join Quiz** code entry (`QF-00012` or `12`), **Assessment Instructions** screen (zero answer leakage), interactive quiz runner with **Focus Mode** and **Exam Sheet** mode, optional 3-rung **Hint Ladder** + confidence check + Focus timer, nested per-student & per-quiz session state, unanswered confirmation, and double-submit token guard.
6. **My Results:** Dedicated review workspace for the active learner's graded attempt with SVG score ring, **Raw Score** vs **Hint-Adjusted Score**, mastery tier, **Personal Mistake Autopsy** + cited **Explain my mistake** RAG, `Incorrect only` filter, retake reset (with unseen-alternative check), and `.md` download.
7. **Attempt History:** Private attempt ledger scoped strictly to the active student profile, displaying past scores and question-level remediation.
8. **My Progress:** Longitudinal subject-level accuracy averages, topic-level missed-question recommendations, and downloadable **Personal Study Report (.md)**.

### AI Engine & 5-Table SQLite Layer (`llm_service.py`, `mock_bank.py`, `db.py`)
- **Live LLM + Demo-Safe Mock Switching:** Official `openai` SDK supporting **OpenAI**, **Google Gemini (OpenAI-compat)**, **Groq**, **OpenRouter**, and **NVIDIA NIM** via `.env`, featuring `Test Connection`, `response_format` fallback, `extract_json()`, 1-shot schema repair, redacted errors, and deterministic **MOCK MODE** (`120` curated MCQs across 5 subjects + `20` dynamic template items).
- **Normalized Core 5-Table Schema + Safe Supplementary Tables (`db.py`):** Preserves `quizzes`, `questions`, `attempts`, `attempt_answers`, and `generation_logs` untouched with `PRAGMA foreign_keys = ON`, CASCADE deletes, and UTC/local timestamp conversion. Supplementary Course Brain tables (`source_documents`, `source_chunks` + `source_chunks_fts`, `chunk_embeddings`, `quiz_workflow`, `question_intelligence`, `question_evidence`) isolate draft/bank items cleanly from published student quizzes and protect cited materials via `ON DELETE RESTRICT`.

### Supported Document Types, Embeddings & Offline Limitations
- **Supported Upload Types (`services/document_ingestion.py`):** `.pdf` (`pymupdf`), `.docx` (`python-docx`), `.pptx` (`python-pptx`), `.xlsx` (`openpyxl`), `.txt`, `.md`, `.csv`, `.json` (enforcing configurable `COURSE_MAX_UPLOAD_MB`).
- **Scanned / Image-Only PDF Limitation:** OCR is intentionally disabled in this milestone. Scanned/image-only PDF pages report `no extractable text` cleanly; partial PDFs receive `ingestion_status = 'partial'`, and all-blank PDFs receive `failed` without inventing text.
- **Offline Retrieval (`OFFLINE LEXICAL` vs Neural Embeddings):** When `EMBEDDING_API_KEY` / `EMBEDDING_MODEL` are not explicitly set (kept strictly separate from chat `LLM_API_KEY`), QuizForge AI runs **SQLite FTS5 BM25 + deterministic NumPy hashed TF-IDF vectors (`256d`)** fused via Reciprocal Rank Fusion. Hashed TF-IDF is a lexical approximation (not a semantic substitute for neural embeddings), and vectors from incompatible models/dimensions are never mixed.

### Receipts Verification, Quality Auditor & Approval Rules (`services/evidence_service.py`, `services/question_auditor.py`)
- **Verbatim Quote Verification:** Every grounded candidate's `evidence_quote` is verified against stored `source_chunks.content` using normalized case- and whitespace-collapsed exact-substring matching (`exact_substring`, minimum `12` chars). Fabricated or unverified quotes fail cleanly (`Evidence check failed`), missing chunks report `Evidence missing`, and native provider citations are stored separately only when genuinely returned by the SDK.
- **Independent Audit Modes (`AI_AUDITED` vs `RULE-BASED`):** Live independent auditing uses `AUDITOR_API_KEY` / `AUDITOR_BASE_URL` / `AUDITOR_MODEL` (falling back to primary `LLM_*` only if configured). Offline or fallback execution is strictly labeled **`RULE-BASED`** (never masquerading as AI-audited).
- **Deterministic Score & Thresholds:** Quality scores (`0`–`100`) are computed deterministically across 10 weighted dimensions. Default thresholds in `.env.example` are **`AUDIT_PASS_THRESHOLD=75.0`** and **`AUDIT_REVISE_THRESHOLD=50.0`**. Deterministic blockers (invalid schema, duplicate options, duplicate stems, missing/unverified quotes) automatically block passing scores and `"pass"` verdicts.
- **Receipt & Provenance Badges:** Receipt states are `Evidence missing`, `Evidence check failed`, `Evidence verified`, and `Faculty approved`; Provenance states are `Bank`, `AI Draft`, `AI Verified`, and `Faculty Approved`. Explicit faculty approval is required before `publish_draft_quiz()` exposes any grounded draft to the Student Portal, and editing published/attempted questions clones a new version (`supersedes_question_id`) to keep attempt history immutable.

### Hint Ladder, Partial Credit & Student Signals (`services/hint_service.py`, `scoring.py`)
- **Three Progressive Grounded Rungs (`HintResult`):**
  1. **Concept Nudge (Rung 1):** Short cue recalling concept/preconditions without revealing answer words or option letters.
  2. **Source Passage (Rung 2):** Verbatim excerpt from linked `question_evidence` or reliable retrieved Course Brain chunk with decisive answer terms masked as `[_____]`, citing filename and sanitized page/section locator.
  3. **Elimination Help (Rung 3):** Eliminates two clearly incorrect options while leaving the correct option plus one plausible distractor unmarked.
- **Anti-Leak & Missing-Evidence Guard:** Deterministic safety checks + optional external auditor hook verify every rung for grounding and zero answer leaks. Unsafe drafts replace with safe generic cues (`replaced_safe_cue`) or disable cleanly (`unavailable`) when no reliable note is found—never inventing a passage and never penalizing unavailable rungs.
- **Non-Stacking Partial Credit Policy:** Default preset **`Standard` (`1.00 / 0.75 / 0.50 / 0.25`)**, plus **`Gentle` (`1.00 / 0.85 / 0.65 / 0.40`)** and **`Strict` (`1.00 / 0.60 / 0.30 / 0.10`)**. Wrong/unanswered responses receive `0.00`. Credit uses **only the highest rung opened per question** (opening Rung 1 then Rung 2 caps credit at `0.50`, not stacked). Faculty can enable/disable hints and switch presets per quiz (`quiz_settings`). **Raw Score** (`attempts.score`) remains completely distinct from **Hint-Adjusted Score**.
- **Optional Confidence & Server-Side Focus Timer:** Confidence (`Guess`, `Sure`, `Certain`) defaults to unset (`None`) and persists alongside `time_seconds`, max `hint_level`, and `awarded_credit` in `attempt_question_diagnostics`. Active timing tracks Focus Mode question visits via a testable clock (`time.monotonic` by default) and pauses automatically when navigating away or switching to Exam Sheet (explicitly documented as server-side rerun timing rather than client-browser idle detection). Individual confidence/timing signals display **only for the current student**, while Faculty Analytics receives strictly aggregate cohort metrics.

---

## Folder Structure

```text
ai-quiz-generator/
├── .streamlit/config.toml        # Obsidian Academic theme, sidebar palette & Google Fonts
├── .env.example                  # Secret-free provider & embedding configuration template
├── .gitignore                    # Excludes .env, .venv/, __pycache__/, .pytest_cache/, quiz_app.db
├── requirements.txt              # Streamlit, Pydantic v2, OpenAI, NumPy, PyMuPDF, python-docx/pptx, openpyxl, Plotly, pytest
├── app.py                        # Thin shell & dual-portal entry router (Role Gate / Faculty / Student)
├── config.py                     # Env settings (LLM_* & separate EMBEDDING_*), QUIZ_DB_PATH, redaction
├── schemas.py                    # Pydantic v2 contracts (QuizRequest, QuizPayload, BankImportRow, GroundedQuizDraftPayload)
├── llm_prompts.py                # Delimited lecturer system prompt & repair prompt builders
├── llm_service.py                # OpenAI-compat client, extract_json, repair, connection check, Mock routing
├── mock_bank.py                  # Subject alias/fuzzy lookup, tag ranking, seeded option shuffle
├── scoring.py                    # Deterministic evaluation, mastery tiers, Markdown & CSV export builders
├── db.py                         # 5-table core schema + supplementary Course Brain migrations & FK guards
├── seed_db.py                    # Idempotent 30-student cohort seeder (10 quizzes, 60 questions, 35 attempts)
├── styles.py                     # Additive Obsidian Academic CSS & escaped HTML UI components
├── data/mock_bank/               # 5 curated academic JSON banks (120 MCQs total)
├── services/                     # Course Brain, Receipts, Hint Ladder & Misconception DNA services:
│   ├── document_ingestion.py     # SHA-256 dedupe & PDF/DOCX/PPTX/XLSX/TXT/MD/CSV/JSON extraction
│   ├── chunking.py               # Page- & heading-aware overlapping chunk builder
│   ├── embedding_service.py      # EmbeddingProvider interface (OpenAI-compat + deterministic hashed TF-IDF)
│   ├── vector_store.py           # SQLite float32 BLOB storage & strict model/dim isolation
│   ├── retrieval_service.py      # Hybrid SQLite FTS5 + Vector RRF search with lexical fallback
│   ├── question_bank_import.py   # Row-level CSV/XLSX/JSON bank importer, dupes & optional PDF proposal
│   ├── knowledge_galaxy.py       # PCA 2D projection, coverage heatmap, duplicate clusters & Fill-This-Gap
│   ├── evidence_service.py       # Normalized exact-substring quote verification, highlights & style examples
│   ├── question_auditor.py       # 10-dimension weighted quality auditor (AI_AUDITED / RULE-BASED + blockers)
│   ├── grounded_generator.py     # Shared grounded generator, untrusted evidence prompts & 1-rewrite loop
│   ├── hint_service.py           # 3-rung grounded Hint Ladder, masking, anti-leak checks & Focus timer
│   ├── misconception_service.py  # Distractor verification, Explain-my-mistake RAG, Reteach & reports
│   ├── adaptive_service.py       # Elo/Rasch-inspired practice heuristic, selector, Mastery Path & Daily 5
│   └── item_health_service.py    # Empirical difficulty/discrimination, cautious mis-key flags & repair proposals
├── views/
│   ├── role_gate.py              # Welcome & Faculty/Student Portal selection gate
│   ├── faculty_portal.py         # Faculty 9-section sidebar, Dr. Ananya Rao profile & LLM controls
│   ├── faculty_builder.py        # AI Generator, Course-Grounded (Receipts) & Manual Builder
│   ├── receipts.py               # Receipts & Approval queue (quote highlight, audit rubric, misconception edit)
│   ├── course_brain.py           # Course Materials, Question Bank Import, Knowledge Galaxy & Coverage History
│   ├── faculty_catalog.py        # Faculty Overview, Question Bank (+ Bank Health), My Quizzes & Assignments
│   ├── bank_health.py            # Self-Healing Bank comparison drawer & immutable revision approvals
│   ├── student_portal.py         # Student 8-section sidebar, Home/Discover/Adaptive/Daily 5/Progress Study Report
│   ├── adaptive_arena.py         # Student Adaptive Practice stepper (Compass HUD) & Daily 5 spaced review
│   ├── arena.py                  # Student- & quiz-isolated quiz runner, Mistake Autopsy & Explain my mistake RAG
│   ├── history.py                # Faculty Results & Analytics (filters, breakdowns, hotspots, exports)
│   ├── radar.py                  # Faculty Misconception Radar, Create Reteach Quiz & Insight Report (.md)
│   ├── lab.py                    # Faculty-only Database & Pydantic Validation Lab
│   └── studio.py                 # Legacy compatibility alias delegating to faculty_builder.render
├── tests/                        # 18 pytest modules covering unit, DB, ingestion, retrieval, Hints, DNA & Adaptive
├── docs/                         # INNOVATION_ARCHITECTURE.md, REQUIREMENT_TRACEABILITY.md & TEST_REPORT.md
├── evidence/                     # db_schema.txt, seed_counts.txt, pytest_output.txt
├── prompt_log/                   # Verbatim saved prompts (01–06, 08–13)
└── screenshots/                  # 13 verified headless PNG screenshots & CAPTURE_GUIDE.md
```

---

## Setup & Execution (Windows PowerShell)

> Use separate statements or `;` in PowerShell (do not chain with `&&`).

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(macOS/Linux alternative: `python3 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`.)*

### 2. Environment Configuration (Mock Mode vs Live LLM Setup)

Copy `.env.example` to `.env` in the project root:
```powershell
Copy-Item .env.example .env
```

- **Option A — Mock Mode (No API Key Required):** Leave `LLM_API_KEY` blank or unchanged. QuizForge AI launches in clearly badged **MOCK MODE** (`Live LLM not configured`) and never makes external network calls.
- **Option B — Enable Live LLM Mode:**
  1. Obtain an API key from **OpenAI**, **Google AI Studio**, **Groq**, **OpenRouter**, or **NVIDIA Build**.
  2. Open `.env` and set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and optional `LLM_TIMEOUT_S=45`.
  3. Restart Streamlit or click **Reload .env** inside the Faculty Portal sidebar (`Engine`), switch **Inference Engine** to **Live LLM**, and click **Test Connection**.

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
| :--- | :--- | :--- |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.5-flash` |
| **Groq** | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| **NVIDIA NIM** | `https://integrate.api.nvidia.com/v1` | `nvidia/llama-3.1-nemotron-70b-instruct` |

> **Security Notice:** Never commit `.env` or share API keys in chat/logs. Keys stay in `.env` and are scrubbed by `config.redact_secret()`.

### 3. Seed Sample Database (`quiz_app.db`)
```powershell
.\.venv\Scripts\python.exe seed_db.py
```
Populates `10` quizzes (5 subjects × Easy/Medium), `60` questions, `180` verified distractor misconception annotations (`question_misconceptions`), and `35` cohort attempts across `30` clearly fictional student profiles (preserving `Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, and `Kabir Singh` plus 25 extended profiles marked `seeded_demo`). Use `seed_db.py --reset --yes` only when intentionally rebuilding sample records cleanly.

### 4. Launch the Application
```powershell
.\.venv\Scripts\streamlit.exe run app.py
```
Open `http://localhost:8501` in your browser, start at **Welcome to QuizForge AI**, and explore both **Faculty Portal** and **Student Portal**.

### 5. Run the Automated Test Suite
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Current verified run: **157 passed** across `18` test modules (`tests/conftest.py` + `QUIZ_DB_PATH` temporary SQLite isolation per test).

---

## Screenshots & Visual Evidence

All **13 submission PNG screenshots** are captured and visually verified under `screenshots/` (`01_app_running.png` through `09b_pydantic_failure_lab.png`, verified at `1440×900` and `1000×800` with zero overflow and zero console/page errors). See the visual evidence inventory and reproducible click-paths in [CAPTURE_GUIDE.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/screenshots/CAPTURE_GUIDE.md) and Section 5 of [PROJECT_REPORT.md](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/PROJECT_REPORT.md).
