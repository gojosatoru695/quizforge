# QuizForge AI — Next-Milestone Innovation Architecture

**Document Status:** Implemented & Verified *(Closed-Loop Features 1–5 Integrated Over Backward-Compatible SQLite Core)*  
**Baseline Starting Commit:** `cb6db0a` -> **Current Milestone:** Dual-Portal Closed Loop (`Course Brain + Knowledge Galaxy`, `Receipts`, `Hint Ladder`, `Misconception DNA`, `Adaptive Compass + Self-Healing Bank`)  
**Target Capabilities:**
1. **Knowledge Galaxy** *(Interactive Course Concept Map + Grounded Retrieval)*
2. **Receipts** *(Evidence-Backed Generation, Independent Audit & Faculty Approval Gate)*
3. **Hint Ladder** *(Progressive 3-Level Scaffolding + Confidence & Time Diagnostics)*
4. **Misconception DNA** *(Distractor-Level Diagnosis & Cognitive Error Fingerprinting)*
5. **Adaptive Compass + Self-Healing Bank** *(Spaced Mastery Routing & Automated Item Health Repair)*

---

## 1. Baseline Audit (Task A)

Inspected directly against checked-in code, `.venv` packages, live `quiz_app.db`, and baseline `pytest -v` output prior to any modifications.

### 1.1 Environment, Runtime & Baseline Test Verification

| Component / Probe | Observed Result | Notes |
| :--- | :--- | :--- |
| **Python / Core Stack** | Python `3.12.10`, Streamlit `1.68.0`, Pydantic `2.14.4`, `openai 3.68.0`, `python-dotenv 1.2.4`, `pandas 3.1.2`, `pillow 13.0.0`, `pytest 9.2.0` | Isolated inside `.venv` |
| **SQLite Engine & FTS5** | SQLite `3.49.1` (`ENABLE_FTS3`, `ENABLE_FTS4`, `ENABLE_FTS5`) | Live `CREATE VIRTUAL TABLE ... USING fts5` + `MATCH` verified (`PASS`) — zero vector DB needed |
| **NumPy Availability** | `numpy 2.5.5` | Installed and ready for `float32` BLOB vector storage & batched cosine similarity |
| **Document Parsers Installed** | None (`pypdf`, `python-docx`, `openpyxl`, `python-pptx` not yet installed) | `.txt`, `.md`, `.csv`, `.json`, `.html` work via Python stdlib; `.pdf`/`.docx`/`.xlsx` require optional lightweight parsers or explicit dependency addition |
| **Git Status** | Clean working tree at commit `cb6db0a` | `.env` and runtime `quiz_app.db` remain excluded via `.gitignore` |
| **Baseline `pytest -v`** | **`116 passed in 48.41s`** (`0` failed, `0` skipped across `10` test files) | Isolated per test via `tests/conftest.py` (`QUIZ_DB_PATH`) |

### 1.2 End-to-End Current Workflows

1. **Application Shell & Role Gate ([app.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/app.py), [role_gate.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/views/role_gate.py)):**
   - Entry calls `st.set_page_config(...)`, `inject_css()`, `_init_session_state()`, `db.init_db()`, then dispatches on `st.session_state["active_role"]` (`None` -> Role Selection Gate; `"faculty"` -> [faculty_portal.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/views/faculty_portal.py); `"student"` -> [student_portal.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/views/student_portal.py)).
   - [studio.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/views/studio.py) exists solely as a backwards-compatibility alias re-exporting `views/faculty_builder.render`.

2. **Faculty Portal Workflows (`views/faculty_portal.py`, `faculty_builder.py`, `faculty_catalog.py`, `history.py`, `lab.py`):**
   - **7-Destination Independent Sidebar:** `Overview`, `Create Quiz`, `Question Bank`, `My Quizzes`, `Assignments & Sessions`, `Results & Analytics`, `Database & Validation Lab`, footer badge (`Dr. Ananya Rao`), Inference Engine controls (`Live LLM` / `Mock Mode`, `Test Connection`, `Reload .env`), `Seed Sample Data`, and `Switch Portal`.
   - **Authoring (`Create Quiz`):** Two creation tabs (`AI Quiz Generator` & `Manual Quiz Builder`) populate an in-session draft (`st.session_state["faculty_draft"]`). Pressing `Validate & Publish Quiz` validates via `QuizPayload.model_validate()` and writes atomically via `db.save_quiz()` into `quizzes`, `questions`, and `generation_logs`.
   - **Catalog & Sessions:** `Question Bank` reads all `questions JOIN quizzes` (`db.get_question_bank()`) and clones items into `faculty_draft`. `My Quizzes` supports preview, `duplicate_quiz()`, JSON export, and 2-step `delete_quiz()` (`ON DELETE CASCADE`). `Assignments & Sessions` exposes deterministic codes `QF-{quiz_id:05d}` (`db.format_quiz_code`).
   - **Analytics & Lab:** `Results & Analytics` filters attempts across 4 dimensions, computes `Subject & Quiz Breakdown`, lists `get_incorrect_question_hotspots()`, renders question-level review cards, and exports `.md`/`.csv`. `Database & Validation Lab` previews the 5 allowlisted SQLite tables, renders the Graphviz ER chart, and exercises 6 fault payloads + `extract_json` parser inputs.

3. **Student Portal Workflows (`views/student_portal.py`, `views/arena.py`):**
   - **6-Destination Independent Sidebar:** `Home`, `Discover Quizzes`, `My Assessments`, `My Results`, `Attempt History`, `My Progress`, plus demo learner switcher (`Aarav Sharma`, `Meera Nair`, `Rohan Verma`, `Ananya Iyer`, `Kabir Singh`).
   - **Discovery -> Join -> Execution -> Review:** Students browse all `quizzes` rows (no workflow filtering yet) or join by `QF-xxxxx` (`db.parse_quiz_code`), read non-spoiler `instructions`, answer in **Focus Mode** or **Exam Sheet** with selections preserved at `st.session_state["student_answers"][student_name][quiz_id][question_id]`, confirm partial submissions, submit with an idempotency token (`arena_submission_token`) calling `db.save_attempt()`, review graded outcomes (`Incorrect only` toggle, `.md` download, Retake), and monitor scoped personal history & subject mastery.

### 1.3 Existing Five-Table Database Schema (`quiz_app.db` PRAGMA Audit)

Every connection executes `PRAGMA foreign_keys = ON;`. Observed live row counts prior to milestone work: `quizzes = 16`, `questions = 90`, `attempts = 11`, `attempt_answers = 65`, `generation_logs = 16`.

| Table | Exact Columns & Constraints (From `sqlite_master` & `PRAGMA`) | Foreign Keys & Indexes |
| :--- | :--- | :--- |
| **`quizzes`** | `quiz_id INTEGER PRIMARY KEY AUTOINCREMENT`, `subject TEXT NOT NULL`, `topic TEXT NOT NULL`, `difficulty TEXT NOT NULL CHECK(difficulty IN ('Easy','Medium'))`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | PK `quiz_id`; no outgoing FKs |
| **`questions`** | `question_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL`, `question_text TEXT NOT NULL`, `option_a TEXT NOT NULL`, `option_b TEXT NOT NULL`, `option_c TEXT NOT NULL`, `option_d TEXT NOT NULL`, `correct_option TEXT NOT NULL CHECK(correct_option IN ('A','B','C','D'))`, `explanation TEXT NOT NULL` | FK `quiz_id -> quizzes(quiz_id) ON DELETE CASCADE`; index `idx_questions_quiz_id` |
| **`attempts`** | `attempt_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL`, `student_name TEXT NOT NULL`, `score INTEGER NOT NULL`, `total_questions INTEGER NOT NULL`, `unanswered INTEGER NOT NULL DEFAULT 0`, `percentage REAL NOT NULL`, `attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | FK `quiz_id -> quizzes(quiz_id) ON DELETE CASCADE`; index `idx_attempts_quiz_id` |
| **`attempt_answers`** | `attempt_id INTEGER NOT NULL`, `question_id INTEGER NOT NULL`, `selected_option TEXT NULL CHECK(selected_option IN ('A','B','C','D'))`, `is_correct INTEGER NOT NULL CHECK(is_correct IN (0,1))`, `PRIMARY KEY(attempt_id, question_id)` | FK `attempt_id -> attempts(attempt_id) ON DELETE CASCADE`; FK `question_id -> questions(question_id) ON DELETE CASCADE`; index `idx_attempt_answers_attempt_id` + autoindex |
| **`generation_logs`** | `log_id INTEGER PRIMARY KEY AUTOINCREMENT`, `quiz_id INTEGER NOT NULL`, `mode TEXT NOT NULL CHECK(mode IN ('LIVE_LLM','MOCK_MODE','SEED'))`, `model_used TEXT`, `validation_status TEXT`, `latency_ms INTEGER`, `raw_json TEXT`, `created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | FK `quiz_id -> quizzes(quiz_id) ON DELETE CASCADE` |

### 1.4 Current Architecture Constraints & Baseline Gaps

- **Lifecycle / Status Gap:** SQLite has no workflow state (`draft`, `published`, `bank`, `archived`). Every row inserted into `quizzes` is immediately returned by `db.get_all_quizzes()` and discoverable in Student Portal. Unsaved work lives solely inside volatile `st.session_state["faculty_draft"]`.
- **Question Bank Gap:** Bank items do not have persisted concepts, Bloom levels, provenance, or review status; curated JSON files ([data/mock_bank/](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/data/mock_bank/python_basics.json)) hold `"tags"`, which are currently discarded on `db.save_quiz()`. Also note [schemas.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/schemas.py) `QuizPayload` enforces 5–10 questions per quiz, whereas bank-import containers may contain arbitrary item counts (1–50+) unless handled cleanly for `bank` workflows.
- **Scoring & Identity Model:** `student_name` is a plain demo selector (not cryptographic auth). `scoring.evaluate()` computes binary correctness (`0`/`1`), `round(correct/total*100, 1)`, and mastery tiers (`>=85% Mastery`, `>=65% Proficient`, `<65% Needs Revision`), with no confidence, time, hint penalty, or misconception fields.
- **LLM Config:** [config.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/config.py) configures a single chat completion endpoint (`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_S`). Independent multi-model auditing and dedicated API embeddings will need additive optional env settings (e.g., `AUDITOR_LLM_*`, `EMBEDDING_*`) falling back cleanly to primary LLM credentials or offline algorithms.
- **Existing Test Coupling (`tests/test_db.py`):** `test_tables_and_mandatory_columns_exact_schema` asserts `tables == {"quizzes", "questions", "attempts", "attempt_answers", "generation_logs"}` and `test_foreign_keys_enforced_and_delete_cascades` asserts `db.table_counts()` has exact 5 keys! Future migration code must either isolate supplementary migrations cleanly (`init_innovation_db()` / explicit migration API + `get_table_preview()` extended allowlist) or update `test_db.py` table-set assertions deliberately so `table_counts()` preserves backward compatibility for core tables.
- **Missing Innovation Layer:** No `services/` package exists yet; zero RAG, document chunking, concept graph, evidence verification, question auditor, hint ladder, misconception diagnosis, adaptive spaced repetition, or item health diagnostics exist in the repository.

---

## 2. End-to-End Closed-Loop System Architecture (Task B)

The five new capabilities form one unified closed learning loop connecting Faculty course materials, verified assessment publishing, telemetry-rich student practice, misconception diagnosis, adaptive routing, and self-healing bank maintenance:

```mermaid
flowchart TD
    UPLOAD["1. Course Upload<br/>(Faculty: PDF/DOCX/MD/TXT/CSV)"] --> EXTRACT["2. Text Extraction<br/>(services/document_ingestion.py -> source_documents)"]
    EXTRACT --> CHUNK["3. Section-Aware Chunking<br/>(services/chunking.py -> source_chunks)"]
    CHUNK --> INDEX["4. Hybrid FTS5 + Vector Indexing<br/>(source_chunks_fts + chunk_embeddings)"]
    INDEX --> GALAXY["5. Knowledge Galaxy<br/>(services/knowledge_galaxy.py -> Concept Map + Coverage)"]

    GALAXY -->|Select Target Concepts| RETRIEVE["6. Grounded Retrieval<br/>(services/retrieval_service.py: RRF FTS5 + Cosine)"]
    RETRIEVE --> GEN["7. Grounded MCQ Generation<br/>(llm_service.py / mock_bank.py -> Draft Quiz)"]
    GEN --> VERIFY["8. Evidence Verification ('Receipts')<br/>(services/evidence_service.py -> question_evidence)"]
    VERIFY --> AUDIT["9. Independent Audit<br/>(services/question_auditor.py -> question_audits)"]
    AUDIT --> REVIEW["10. Faculty Approval Gate<br/>(Approve / Edit / Reject -> question_intelligence)"]
    REVIEW -->|Status: approved| PUB["11. Publish Assessment<br/>(quiz_workflow: draft -> published + QF-xxxxx)"]

    PUB --> ATTEMPT["12. Student Attempt<br/>(views/arena.py -> Focus / Exam Sheet)"]
    ATTEMPT --> SIGNALS["13. Hint Ladder + Confidence + Time<br/>(services/hint_service.py -> attempt_question_diagnostics)"]
    SIGNALS -->|Score + Partial Credit| DIAG["14. Misconception DNA Diagnosis<br/>(services/misconception_service.py -> error_class + misconception_id)"]
    DIAG --> ADAPT["15. Adaptive Compass<br/>(services/adaptive_service.py -> student_concept_mastery + review_schedule)"]
    DIAG --> HEALTH["16. Self-Healing Bank Review<br/>(services/item_health_service.py -> question_item_stats + suspected_miskey)"]

    HEALTH -->|Flag Bad Items -> Needs Review / Clone-Retire| REVIEW
    ADAPT -->|Next Targeted Practice / Due Concepts| ATTEMPT
    ADAPT -->|Updated Cohort & Student Mastery| REFRESH["17. Galaxy Refresh<br/>(Coverage + Mastery Ring Update)"]
    HEALTH -->|Updated Item Quality Health| REFRESH
    REFRESH --> GALAXY
```

---

## 3. Feature-by-Feature Engineering Specification (Task B)

### Feature 1 — Knowledge Galaxy
- **User & Portal:** Faculty Portal (*Course Knowledge & Concept Galaxy* view + target concept picker inside *Create Quiz*); Student Portal (*Personal Concept Mastery Galaxy* inside *My Progress*).
- **Primary User Problem:** Faculty cannot see which lecture topics inside uploaded syllabi or notes lack MCQ coverage, and students cannot visualize how missed questions cluster across interconnected course concepts.
- **Inputs & Outputs:**
  - *Inputs:* Uploaded course documents (`.txt`, `.md`, `.csv`, `.html`, `.pdf`, `.docx`), concept/tag metadata from `question_intelligence`, cohort/student mastery from `student_concept_mastery`, and `question_item_stats` flags.
  - *Outputs:* Persisted documents (`source_documents`), indexed chunks (`source_chunks`, `source_chunks_fts`, `chunk_embeddings`), interactive concept constellation visualization (coverage %, question count, weak/misconception hotspots, due reviews), and click-to-filter grounded quiz launch triggers.
- **Service / Module Owners:** `services/document_ingestion.py`, `services/chunking.py`, `services/embedding_service.py`, `services/vector_store.py`, `services/retrieval_service.py`, `services/knowledge_galaxy.py`.
- **Database Entities:** `source_documents`, `source_chunks`, `source_chunks_fts`, `chunk_embeddings`, `question_intelligence`, `question_evidence`, `student_concept_mastery`.
- **Failure / Empty States:** Empty course library renders an onboarding dropzone + "Load Curated Knowledge Pack" button backed by sample course notes; zero-byte/corrupt/scanned-image PDF sets `ingestion_status='failed'` and surfaces actionable `extraction_error`; duplicate SHA-256 upload reuses the existing `source_documents` row with a duplicate notice.
- **Offline Fallback:** SQLite FTS5 (`porter unicode61` tokenizer) + NumPy signed feature-hashed TF-IDF embeddings (`vector_kind='hashed_tfidf'`) + deterministic NLP noun-phrase/heading concept extractor work 100% offline with zero API calls.
- **Automated & Manual Proof:** Automated unit tests for SHA-256 dedupe, chunk boundary/locator accuracy, FTS5 + same-space vector cosine RRF retrieval, and graph node/edge integrity; manual verification of uploading sample notes, inspecting Galaxy nodes/gaps, and generating a quiz from a low-coverage node.

### Feature 2 — Receipts *(Evidence Verification + Independent Audit + Faculty Approval)*
- **User & Portal:** Faculty Portal (*Create Quiz → Grounded Drafts & Audit Queue*, *My Quizzes → Evidence Receipts*, *Question Bank → Provenance Inspector*); Student Portal (post-submission *Review Answers* displays source page/section citation **strictly after submission** so answers never leak beforehand).
- **Primary User Problem:** AI-generated MCQs often hallucinate facts, exhibit circular or ambiguous distractors, or pass surface JSON validation while containing subtle factual/pedagogical flaws.
- **Inputs & Outputs:**
  - *Inputs:* Draft quiz request + retrieved `source_chunks`, generated MCQ candidates (`LLM` or `Mock`), faculty manual edits/approve/reject actions.
  - *Outputs:* Verbatim `evidence_quote` + `source_locator` stored in `question_evidence`, structured rubric audit report (`clarity`, `single_correct`, `distractor_plausibility`, `grounding_consistency`, `bloom_level`, `verdict`, `quality_score`) in `question_audits`, lifecycle transition via `quiz_workflow` (`draft` -> `published`) and `question_intelligence` (`needs_review` -> `approved`/`rejected`).
- **Service / Module Owners:** `services/evidence_service.py`, `services/question_auditor.py`, plus `db.py` workflow queries.
- **Database Entities:** `quiz_workflow`, `question_intelligence`, `question_evidence`, `question_audits`, `source_chunks`.
- **Failure / Empty States:** Unmatched AI quote gets marked unverified / low grounding score and blocks auto-publish (`review_status='needs_review'`); auditor endpoint errors degrade cleanly to deterministic rubric checks with `auditor_provider='local_heuristic'`; trying to delete a `source_document` whose chunks have attached `question_evidence` is blocked by `ON DELETE RESTRICT` + explicit Integrity Warning UI offering **Archive document** instead.
- **Offline Fallback:** Exact/fuzzy substring matcher (`difflib` + token overlap against FTS5 hits) links evidence receipts offline; offline rule-based `question_auditor` checks stem/option length skew, negation traps, "all/none of the above", option overlap, and quote token support.
- **Automated & Manual Proof:** Unit tests proving `draft` quizzes never leak into Student Portal queries, `RESTRICT` blocks unsafe source deletion with evidence attached, audit verdicts flag flawed distractors, and post-submission receipts display source page/section correctly.

### Feature 3 — Hint Ladder *(Scaffolded Assistance + Confidence & Time Signals)*
- **User & Portal:** Student Portal (*My Assessments → Focus Mode / Exam Sheet runner* & *My Results*); aggregated signals surface in Faculty Portal (*Results & Analytics* and *Self-Healing Bank*).
- **Primary User Problem:** Binary scoring treats blind guesses, partial scaffolded understanding, and confident errors identically, while students stuck mid-question abandon quizzes instead of getting progressive learning nudges.
- **Inputs & Outputs:**
  - *Inputs:* Active question + optional `question_evidence` quote, student click ("Request Hint Level 1 / 2 / 3"), confidence selection (`guess`, `sure`, `certain` optional), and elapsed seconds measured cleanly across question focus timestamps.
  - *Outputs:* Progressive non-spoiling hints (Level 1: Concept Nudge, Level 2: Constraint / Distractor Elimination Clue, Level 3: Worked Micro-Example), binary correctness untouched in `attempt_answers.is_correct`, plus `awarded_credit` (`1.0 / 0.85 / 0.65 / 0.40` when correct; `0.0` when wrong/blank), `hint_level`, `confidence`, and `time_seconds` persisted in `attempt_question_diagnostics`.
- **Service / Module Owners:** `services/hint_service.py`, extending `scoring.py` & `views/arena.py`.
- **Database Entities:** `attempt_question_diagnostics` (companion 1:1 per `(attempt_id, question_id)` keeping `attempt_answers` schema & binary truth untouched), `question_evidence`, `questions`.
- **Failure / Empty States:** If Live LLM is unavailable when requesting hints, structured hints derive deterministically from `explanation` (redacting the answer letter/text at Levels 1–2) and linked `evidence_quote`; fast clicks or page switches clamp `time_seconds` cleanly (`>= 0.0`, capped per interaction window against idle browser spikes).
- **Offline Fallback:** Rule-based sentence template & explanation-decomposition generator produces all 3 progressive levels cleanly without any LLM call and strips exact option literals to prevent key leakage.
- **Automated & Manual Proof:** Unit tests verifying progressive hint credit math (`1.0`, `0.85`, `0.65`, `0.40`, `0.0`), zero leak of `correct_option` inside Levels 1–2 offline hints, state survival of `(hint_level, confidence, time_seconds)` across Focus Mode <-> Exam Sheet switches, and untouched binary `attempts.score`.

### Feature 4 — Misconception DNA *(Distractor Taxonomy + Diagnostic Fingerprinting)*
- **User & Portal:** Faculty Portal (*Create Quiz / Auditor* generates option-level misconceptions; *Results & Analytics → Misconception DNA Hotspots*); Student Portal (*My Results* & *My Progress → Misconception DNA Profile*).
- **Primary User Problem:** Seeing "Incorrect" rarely explains *which flawed mental model* caused the mistake—or distinguish a high-confidence misconception from a rushed slip or lucky guess.
- **Inputs & Outputs:**
  - *Inputs:* Generated/curated distractor labels (`question_misconceptions`), selected option (`A/B/C/D`), `is_correct`, `confidence`, `hint_level`, and `time_seconds`.
  - *Outputs:* Deterministic `error_class` classification (`mastered_direct`, `scaffolded_success`, `lucky_guess`, `careless_slip`, `conceptual_gap`, `confident_misconception`, `unanswered`), linked `misconception_id`, student error-pattern profile (top recurring cognitive trap & remediation cue), and cohort misconception distributions for instructors.
- **Service / Module Owners:** `services/misconception_service.py`.
- **Database Entities:** `question_misconceptions`, `attempt_question_diagnostics`, `source_chunks`.
- **Failure / Empty States:** Questions imported before misconception tagging display generic option-contrast remediation from `questions.explanation` rather than blank panels; zero-attempt learners see a clean neutral baseline explaining how DNA unlocks after first assessment.
- **Offline Fallback:** Deterministic decision-matrix classifier maps `(is_correct, confidence, hint_level, time_seconds)` to `error_class` offline cleanly; curated bank distractors & rule-based explanation extractors populate fallback `question_misconceptions`.
- **Automated & Manual Proof:** Unit tests covering all `error_class` decision boundaries (e.g., wrong + `certain` -> `confident_misconception`, correct + `guess` -> `lucky_guess`), FK integrity on `misconception_id`, and Faculty/Student DNA rollup queries.

### Feature 5 — Adaptive Compass + Self-Healing Bank
- **User & Portal:** Student Portal (*Home*, *Discover Quizzes → Recommended Next Practice*, *My Assessments → Launch Adaptive Compass Drill*, *My Progress*); Faculty Portal (*Question Bank / My Quizzes → Bank Health & Self-Healing Queue*).
- **Primary User Problem:** Static quizzes bore high-mastery learners while repeating uncalibrated questions; meanwhile broken, miskeyed, or ambiguous questions degrade trust across cohorts until manually noticed.
- **Inputs & Outputs:**
  - *Inputs:* Student `attempt_question_diagnostics`, `question_intelligence.concept`, `attempt_answers` cohort logs, and item difficulty/response history.
  - *Outputs:* Updated `student_concept_mastery` (`ability_estimate`, `mastery_score`, `attempt_count`) + spaced-repetition `student_review_schedule` (`due_date`, `interval_days`), adaptive quiz assembly (`quiz_workflow.source_type='adaptive'`) picking due/frontier items cleanly without answer spoilers, AND `question_item_stats` flagging `suspected_miskey` / `low_discrimination` / `too_hard_or_ambiguous` items for Faculty one-click clone-and-retire repair.
- **Service / Module Owners:** `services/adaptive_service.py`, `services/item_health_service.py`, `services/knowledge_galaxy.py` (refresh hook).
- **Database Entities:** `student_concept_mastery`, `student_review_schedule`, `question_item_stats`, `quiz_workflow`, `question_intelligence`.
- **Failure / Empty States:** Fewer than `N` cohort attempts (`attempt_count < 5`) marks `discrimination_estimate = NULL` with `insufficient_data` badge instead of noisy statistical alarms; empty due-review queue invites student to explore unattempted concepts from Knowledge Galaxy.
- **Offline Fallback:** Entirely deterministic local Python & SQLite math (EWMA mastery update, SM-2-style interval spacing, upper/lower-quartile discrimination & distractor skew checks) — zero network dependency.
- **Automated & Manual Proof:** Unit tests validating ability convergence in `[0, 1]`, spaced-interval scheduling on right vs wrong answers, `suspected_miskey` trigger when wrong option >50% & high scorers miss it, and immutability of historical attempts when a repaired clone replaces a flagged published item.

---

## 4. Safe Supplementary Database Schema Design (Task C)

All 5 existing core tables (`quizzes`, `questions`, `attempts`, `attempt_answers`, `generation_logs`) keep **100% identical column definitions, PKs, FKs, and CHECK constraints**. Every timestamp uses UTC (`CURRENT_TIMESTAMP` converted via existing `db.to_local()` for display only). All 12 supplementary relational tables (+1 FTS5 external-content index) below use idempotent `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` statements with `PRAGMA foreign_keys = ON`.

### 4.1 Integrity & Visibility Rules Locked Into Design
1. **Single Authoritative Stores:** `questions` stays the sole canonical MCQ content store; `attempt_answers` stays the sole selected-answer & binary-correctness record (`attempt_question_diagnostics` augments it without altering `attempts.score`).
2. **Workflow Visibility (`quiz_workflow`):**
   - Student Portal queries (`Home`, `Discover Quizzes`, `Join by Code`) filter strictly on `qw.status = 'published'`.
   - `draft` quizzes save cleanly in `quizzes`/`questions` + `quiz_workflow(status='draft')` so Faculty never lose work on reload, remaining invisible to learners.
   - `bank` containers hold imported/curated standalone pools visible inside Faculty `Question Bank`, invisible in Student catalog.
   - Migration backfills all pre-existing/seeded `quizzes` rows to `status = 'published'`, `quiz_code = format_quiz_code(quiz_id)`.
3. **Immutability of Published Questions:** Published `questions` referenced by historical `attempt_answers` (or `status='published'` quizzes) are never mutated in place. Faculty repairs clone the corrected question into a new draft/published quiz version or retire/archive the faulty container so historical review reports always reflect the exact wording and key shown to the student.
4. **Source Evidence Protection (`ON DELETE RESTRICT`):** Deleting a `source_document` attempts cascading deletion of `source_chunks`, which `question_evidence(chunk_id) ON DELETE RESTRICT` blocks automatically if any question cites it—surfacing an explicit integrity alert recommending document archiving (`ingestion_status = 'archived'`) or detaching draft-only evidence.

### 4.2 Supplementary Table Specifications (12 Tables + FTS5)

| # | Table | Exact Columns, Types, Keys & Constraints (UTC Timestamps) | Indexes & Delete Rule |
| :--- | :--- | :--- | :--- |
| **1** | `source_documents` | `document_id INTEGER PRIMARY KEY AUTOINCREMENT`, `original_filename TEXT NOT NULL`, `content_sha256 TEXT NOT NULL UNIQUE`, `file_type TEXT NOT NULL CHECK(file_type IN ('txt','md','csv','json','html','pdf','docx','xlsx'))`, `file_size INTEGER NOT NULL CHECK(file_size >= 0)`, `page_or_sheet_count INTEGER NOT NULL DEFAULT 1 CHECK(page_or_sheet_count >= 1)`, `ingestion_status TEXT NOT NULL CHECK(ingestion_status IN ('pending','indexed','failed','archived'))`, `extraction_error TEXT NULL`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP` | Unique index on `content_sha256`; index `idx_source_docs_status(ingestion_status)` |
| **2** | `source_chunks` | `chunk_id INTEGER PRIMARY KEY AUTOINCREMENT`, `document_id INTEGER NOT NULL REFERENCES source_documents(document_id) ON DELETE CASCADE`, `chunk_index INTEGER NOT NULL CHECK(chunk_index >= 0)`, `page_number INTEGER NULL CHECK(page_number >= 1)`, `section_title TEXT NULL`, `source_locator TEXT NOT NULL`, `content TEXT NOT NULL`, `content_sha256 TEXT NOT NULL`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `UNIQUE(document_id, chunk_index)` | `idx_source_chunks_doc_id(document_id)`; synced to `source_chunks_fts` (`FTS5`, `porter unicode61`) |
| **3** | `chunk_embeddings` | `chunk_id INTEGER PRIMARY KEY REFERENCES source_chunks(chunk_id) ON DELETE CASCADE`, `provider TEXT NOT NULL`, `model TEXT NOT NULL`, `dimensions INTEGER NOT NULL CHECK(dimensions > 0)`, `vector_blob BLOB NOT NULL`, `vector_kind TEXT NOT NULL CHECK(vector_kind IN ('dense_neural','hashed_tfidf'))`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP` | `idx_chunk_emb_space(provider, model, dimensions, vector_kind)` *(prevents cross-model vector mixing)* |
| **4** | `quiz_workflow` | `quiz_id INTEGER PRIMARY KEY REFERENCES quizzes(quiz_id) ON DELETE CASCADE`, `status TEXT NOT NULL CHECK(status IN ('draft','published','bank','archived'))`, `quiz_code TEXT UNIQUE NULL`, `source_type TEXT NOT NULL CHECK(source_type IN ('ai_generated','ai_grounded','manual','seed','bank_import','adaptive'))`, `published_at TIMESTAMP NULL`, `updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP` | `idx_quiz_workflow_status(status)`; unique `quiz_code` |
| **5** | `question_intelligence` | `question_id INTEGER PRIMARY KEY REFERENCES questions(question_id) ON DELETE CASCADE`, `concept TEXT NOT NULL`, `bloom_level TEXT NOT NULL DEFAULT 'Understand' CHECK(bloom_level IN ('Remember','Understand','Apply','Analyze','Evaluate','Create'))`, `tags_json TEXT NOT NULL DEFAULT '[]'`, `provenance TEXT NOT NULL CHECK(provenance IN ('faculty','bank_import','ai_draft','ai_verified'))`, `quality_score REAL NULL CHECK(quality_score IS NULL OR (quality_score >= 0.0 AND quality_score <= 100.0))`, `review_status TEXT NOT NULL CHECK(review_status IN ('draft','needs_review','approved','rejected'))`, `prompt_version TEXT NOT NULL DEFAULT 'v1'`, `generator_model TEXT NULL`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP` | `idx_qi_concept(concept)`, `idx_qi_review_status(review_status)` |
| **6** | `question_evidence` | `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `chunk_id INTEGER NOT NULL REFERENCES source_chunks(chunk_id) ON DELETE RESTRICT`, `evidence_quote TEXT NOT NULL`, `verification_method TEXT NOT NULL CHECK(verification_method IN ('exact_substring','fuzzy_token','fts_overlap','llm_verified','faculty_linked'))`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `PRIMARY KEY (question_id, chunk_id)` | `idx_q_ev_chunk(chunk_id)`; **`RESTRICT` protects evidence-backed questions from source deletion** |
| **7** | `question_audits` | `audit_id INTEGER PRIMARY KEY AUTOINCREMENT`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `auditor_provider TEXT NOT NULL`, `auditor_model TEXT NOT NULL`, `quality_score REAL NOT NULL CHECK(quality_score >= 0.0 AND quality_score <= 100.0)`, `verdict TEXT NOT NULL CHECK(verdict IN ('pass','flag','fail'))`, `audit_json TEXT NOT NULL`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP` | `idx_qa_question_id(question_id)` |
| **8** | `question_misconceptions` | `misconception_id INTEGER PRIMARY KEY AUTOINCREMENT`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `option_key TEXT NOT NULL CHECK(option_key IN ('A','B','C','D'))`, `misconception_label TEXT NOT NULL DEFAULT 'unclassified'`, `description TEXT NOT NULL DEFAULT ''`, `corrective_explanation TEXT NOT NULL DEFAULT ''`, `supporting_chunk_id INTEGER NULL REFERENCES source_chunks(chunk_id) ON DELETE SET NULL`, `evidence_quote TEXT NOT NULL DEFAULT ''`, `verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1))`, `source TEXT NOT NULL DEFAULT 'unclassified' CHECK(source IN ('ai_verified','faculty','bank_import','rule_based','unclassified'))`, `created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `UNIQUE(question_id, option_key)` | `idx_qm_question_id(question_id)`, `idx_qm_label(misconception_label)` |
| **9** | `attempt_question_diagnostics` + `attempt_origin` | `attempt_question_diagnostics`: `diagnostic_id INTEGER PRIMARY KEY AUTOINCREMENT`, `attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `confidence TEXT NULL CHECK(confidence IN ('guess','sure','certain'))`, `time_seconds REAL NOT NULL DEFAULT 0.0 CHECK(time_seconds >= 0.0)`, `hint_level INTEGER NOT NULL DEFAULT 0 CHECK(hint_level BETWEEN 0 AND 3)`, `awarded_credit REAL NOT NULL CHECK(awarded_credit >= 0.0 AND awarded_credit <= 1.0)`, `credit_preset TEXT NOT NULL DEFAULT 'standard'`, `evidence_chunk_id INTEGER NULL`, `evidence_quote TEXT`, `evidence_locator TEXT`, `error_class TEXT NULL`, `misconception_id INTEGER NULL`, `UNIQUE(attempt_id, question_id)`; plus `attempt_origin(attempt_id PK FK, origin IN ('live_demo','seeded_demo'), seed_profile)` | `idx_aqd_attempt_id`, `idx_aqd_question_id`, `idx_aqd_error_class`, `idx_ao_origin` |
| **10** | `student_concept_mastery` | `student_name TEXT NOT NULL`, `subject TEXT NOT NULL`, `concept TEXT NOT NULL`, `ability_estimate REAL NOT NULL DEFAULT 0.50 CHECK(ability_estimate >= 0.05 AND ability_estimate <= 0.95)`, `mastery_band TEXT NOT NULL DEFAULT 'Building Baseline'`, `raw_correct_count INTEGER NOT NULL DEFAULT 0`, `raw_attempt_count INTEGER NOT NULL DEFAULT 0`, `hint_adjusted_credit_sum REAL NOT NULL DEFAULT 0.0`, `last_delta REAL NOT NULL DEFAULT 0.0`, `updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP`, `PRIMARY KEY (student_name, subject, concept)` | `idx_scm_student(student_name, subject)` |
| **11** | `question_item_stats` | `question_id INTEGER PRIMARY KEY REFERENCES questions(question_id) ON DELETE CASCADE`, `attempt_count INTEGER NOT NULL DEFAULT 0`, `correct_count INTEGER NOT NULL DEFAULT 0`, `empirical_difficulty REAL NULL`, `distractor_counts_json TEXT NOT NULL`, `dead_distractors_json TEXT NOT NULL`, `discrimination_estimate REAL NULL`, `suspected_miskey INTEGER NOT NULL DEFAULT 0`, `difficulty_mismatch INTEGER NOT NULL DEFAULT 0`, `health_flags_json TEXT NOT NULL`, `faculty_resolution TEXT NOT NULL DEFAULT 'open'`, `resolution_note TEXT NOT NULL DEFAULT ''`, `updated_at TIMESTAMP` | `idx_qis_miskey(suspected_miskey)` |
| **12** | `student_review_schedule` | `schedule_id INTEGER PRIMARY KEY AUTOINCREMENT`, `student_name TEXT NOT NULL`, `question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE`, `subject TEXT NOT NULL`, `concept TEXT NOT NULL`, `next_due_at TIMESTAMP NOT NULL`, `interval_days REAL NOT NULL DEFAULT 1.0`, `repetition_count INTEGER NOT NULL DEFAULT 0`, `last_reviewed_at TIMESTAMP NULL`, `status TEXT NOT NULL DEFAULT 'due' CHECK(status IN ('pending','due','completed','snoozed'))`, `UNIQUE(student_name, question_id)` | `idx_srs_student_due(student_name, next_due_at, status)` |
| **13** | `adaptive_sessions` + `adaptive_session_items` | Session metadata (`student_name`, `subject`, `concepts_json`, `target_length`, `hints_enabled`, `status`, `answered_count`, `raw_correct_count`, `hint_adjusted_sum`) + per-step history (`step_number`, `question_id`, `concept`, `selection_reason`, `selected_option`, `is_correct`, `confidence`, `hint_level`, `awarded_credit`, `time_seconds`, `theta_before`, `theta_after`) | `idx_as_student`, `idx_asi_session` |
| **14** | `question_repair_proposals` | `proposal_id PK`, `source_question_id FK -> questions ON DELETE CASCADE`, `candidate_question_id FK -> questions ON DELETE SET NULL`, proposed fields (`text`, `a..d`, `correct_option`, `explanation`, `evidence_chunk_id`, `evidence_quote`, `audit_score`, `audit_verdict`, `findings_json`, `trigger_flags_json`, `repair_mode`), `status CHECK(pending/approved/rejected/snoozed/false_positive)`, `reviewer_note` | `idx_qrp_status(status, source_question_id)` |
| **15** | `galaxy_coverage_events` | `event_id PK`, `question_id FK -> questions`, `subject`, `concept`, `source_document_id FK -> source_documents`, `action`, `actor`, `created_at` | `idx_gce_subject(subject, concept)` |

> **Compatibility Safeguard for `db.py` & `tests/test_db.py`:** Existing core API `db.table_counts()` retains its 5-key return signature so baseline core integrity checks remain untouched; supplementary table counts live in a separate `db.supplementary_table_counts()` / `db.all_table_counts()` helper, and `db.ALLOWED_TABLES` / `get_table_preview()` can expose inspectable views cleanly in Faculty Lab.

---

## 5. Modular Service & UI File Plan (Task D)

All domain business logic stays out of `views/` inside pure/DB-isolated `services/` modules following existing project conventions (type hints, docstrings, Pydantic models where crossing module boundaries, parameterized SQL):

### 5.1 Planned New Modules (`services/` & UI Panels)
- **`services/__init__.py`** — Package marker.
- **`services/document_ingestion.py`** — Uploaded stream normalization, SHA-256 deduplication, deterministic page/sheet extraction (`.txt`, `.md`, `.csv`, `.json`, `.html`, plus `.pdf`/`.docx`/`.xlsx` via optional parsers), `source_documents` persistence, safe archive/detach workflow.
- **`services/chunking.py`** — Section/heading-preserving recursive token/character splitter with overlap, locator formatting (`Page N · Section`), `source_chunks` persistence, `source_chunks_fts` synchronization.
- **`services/embedding_service.py`** — OpenAI-compatible embeddings client (`EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` / `EMBEDDING_MODEL` fallback to `LLM_*`) and offline `hashed_tfidf` NumPy vector encoder.
- **`services/vector_store.py`** — `numpy.float32` BLOB pack/unpack, strict `(provider, model, dimensions, vector_kind)` filter, vectorized cosine top-K lookup.
- **`services/retrieval_service.py`** — FTS5 BM25 + same-space vector cosine Reciprocal Rank Fusion (RRF) returning ranked grounded context chunks.
- **`services/knowledge_galaxy.py`** — Concept graph builder (concept extraction, inter-concept co-occurrence edges, bank coverage %, student mastery overlay, SVG/Altair graph view-models).
- **`services/evidence_service.py`** — Quote verification (`exact_substring`, `fuzzy_token`, `fts_overlap`, `llm_verified`), `question_evidence` CRUD, pre-delete integrity scanner.
- **`services/question_auditor.py`** — Independent second-opinion audit pass (distinct `AUDITOR_LLM_*` config or offline pedagogical lint rules), writing `question_audits` & `question_intelligence`.
- **`services/hint_service.py`** — 3-level progressive Hint Ladder generator & credit multiplier calculator (`1.0 / 0.85 / 0.65 / 0.40`).
- **`services/misconception_service.py`** — Option-level `question_misconceptions` generator, `(is_correct, confidence, hint_level, time_seconds)` error classifier, Student & Cohort DNA aggregator.
- **`services/adaptive_service.py`** — `student_concept_mastery` ability updates, SM-2 spaced review scheduler (`student_review_schedule`), and adaptive quiz generator selecting due/weak items.
- **`services/item_health_service.py`** — `question_item_stats` recomputation, `suspected_miskey` & low-discrimination detector, and immutable clone-and-retire remediation helper.

### 5.2 Planned Updates to Existing Modules (Future Phases Only)
- **`requirements.txt` & `.env.example`:** Add lightweight document extractors (`pypdf`, `python-docx`, `openpyxl`) and optional `AUDITOR_LLM_*` / `EMBEDDING_*` comments.
- **`config.py`:** Add `get_embedding_config()` and `get_auditor_llm_config()` with placeholder/redaction parity.
- **`schemas.py`:** Add Pydantic v2 contracts (`SourceDocumentOut`, `GroundedQuestionReceipt`, `AuditReport`, `DiagnosticInput`, `AdaptiveQuizPlan`) without altering `QuizRequest` / `QuizPayload` / `MCQItem` contracts used by existing tests.
- **`db.py` & `seed_db.py`:** Add supplementary migration tables & indexes (`_INNOVATION_SCHEMA_SQL`), backfill existing `quizzes` -> `quiz_workflow(status='published')`, seed baseline concepts/misconceptions/mastery for existing 10 sample quizzes cleanly on `--reset` or upgrade, filter `get_published_quizzes()` for Student Portal.
- **`scoring.py`:** Add optional weighted credit & confidence-calibration helpers while preserving existing `evaluate()` return structure.
- **`llm_prompts.py` & `llm_service.py`:** Grounded prompt templates citing chunk IDs + optional audit & misconception generation wrappers.
- **UI Views (`views/faculty_portal.py`, `faculty_builder.py`, `faculty_catalog.py`, `history.py`, `lab.py`, `student_portal.py`, `arena.py`, `styles.py`):** Surface Knowledge Galaxy views, Faculty Upload/Review Queue & Self-Healing Queue, and Student Hint Ladder / Confidence / Adaptive Compass / Misconception DNA panels.

---

## 6. Phased Implementation Checklist, Test Seams & Risk Register (Task E)

### 6.1 Phased Implementation Checklist & Test Seams

- [x] **Phase 1 — Schema Migration & Workflow Guard:** Added Feature 1 supplementary tables (`source_documents`, `source_chunks` + `source_chunks_fts`, `chunk_embeddings`, `quiz_workflow`, `question_intelligence`, `question_evidence`) + legacy `quiz_workflow` backfill in `db.py`; introduced `get_published_quizzes()` and `published_only=True` student lookup while keeping all core 5-table assertions intact.
- [x] **Phase 2 — Ingestion, Chunking, Embeddings & Knowledge Galaxy:** Built `services/document_ingestion.py`, `services/chunking.py`, `services/embedding_service.py`, `services/vector_store.py`, `services/retrieval_service.py`, `services/question_bank_import.py`, `services/knowledge_galaxy.py`, and Faculty UI `views/course_brain.py` (`Course Materials`, `Question Bank Import`, `Knowledge Galaxy`, `Retrieval Inspector`).
- [x] **Phase 3 — Receipts (Grounded Generation, Evidence Verification & Auditor):** Built `services/evidence_service.py` (normalized exact-substring matching + `<mark>` highlight spans + non-duplicate style example selection), `services/question_auditor.py` (10-dimension weighted rubric, `AI_AUDITED` vs explicit `RULE-BASED` fallback, `AUDIT_PASS_THRESHOLD`/`AUDIT_REVISE_THRESHOLD` deterministic blockers), `services/grounded_generator.py` (untrusted `<evidence_chunk>` delimiters & 1-rewrite repair loop), `question_audits` & `question_receipt_events` tables + immutable `edit_question_versioned()`, `views/receipts.py` Faculty Approval Queue, strict `publish_draft_quiz()` gate, and 3-state Knowledge Galaxy visualization (`approved_question`, `verified_question`, `draft_question`) verified in `tests/test_receipts.py`.
- [x] **Phase 4A — Hint Ladder, Partial Credit & Student Signals:** Implemented `services/hint_service.py` (linked/retrieved grounding, Rung 1–3 generation, `[_____]` masking, deterministic + auditor anti-leak replacement/disablement, testable `focus_question_timer`/`pause_timer`), `quiz_settings` & `attempt_question_diagnostics` persistence in `db.py`, configurable `standard` (`1.00/0.75/0.50/0.25`), `gentle` (`1.00/0.85/0.65/0.40`), and `strict` (`1.00/0.60/0.30/0.10`) schedules in `scoring.py`, student runner + non-punitive feedback + privacy-scoped results in `views/arena.py` & `views/student_portal.py`, and Faculty per-quiz controls + aggregate cohort hint analytics (`tests/test_hint_ladder.py`).
- [x] **Phase 4B — Misconception DNA (Authoring Verification, Cautious Diagnostics, Autopsy RAG, Radar & Reports):** Implemented `question_misconceptions` + `attempt_origin` persistence in `db.py`, independent distractor verifier (`unclassified` guard when mismatched/generic) & Course Brain `Explain my mistake` RAG (`status="insufficient_evidence"` honest refusal; zero student PII sent to LLMs) in `services/misconception_service.py`, cautious deterministic `scoring.classify_answer_signal()` (`careless_slip`, `likely_misconception`, `knowledge_gap`, `possible_lucky_guess`, `understood`, conservative `unclassified`), editable misconception drawers in `views/receipts.py` & `views/faculty_builder.py`, Student Personal Mistake Autopsy + Study Report (`.md`) in `views/arena.py` & `views/student_portal.py`, Faculty **Misconception Radar** (`views/radar.py`) enforcing `MISCONCEPTION_RADAR_MIN_SAMPLE=5` + seeded-vs-live distinction + `Create Reteach Quiz` (bank-first -> Receipts draft) + Faculty Insight Report (`.md`), and expanded deterministic 30-fictional-student cohort seeding with `--reset --yes` safety in `seed_db.py` (`tests/test_misconception_dna.py`).
- [x] **Phase 5 — Adaptive Compass, Self-Healing Bank & Galaxy Refresh:** Implemented `services/adaptive_service.py` (bounded Elo/Rasch-inspired learning-practice heuristic keeping raw vs hint-adjusted sums separate, ~70% challenge selection across published/approved non-retired items with sparse fallback & plain-language selection reasons, target/stabilization stopping rules, Course Brain Mastery Paths, **Daily 5** genuine spaced-review scheduler, and unseen-variant retake suggestions), `services/item_health_service.py` (minimum-threshold empirical difficulty, variance-gated discrimination, dead-distractor and cautious mis-key detectors, non-destructive `question_repair_proposals`, and immutable versioned approval with `is_retired` exclusion), `views/adaptive_arena.py` & `views/bank_health.py` (nested cleanly inside Question Bank with zero duplicate nav), and `galaxy_coverage_events` feedback loop updating Knowledge Galaxy untested zones strictly upon explicit approval (`tests/test_adaptive_and_healing.py`).

### 6.2 Offline vs API-Dependent Capability Matrix

| Capability | Fully Offline Execution Mode | Enhanced API Execution Mode |
| :--- | :--- | :--- |
| **Ingestion & Chunking** | Exact text/MD/CSV/HTML extraction + PDF/DOCX/XLSX local libs (100% offline) | N/A |
| **Indexing & Retrieval** | SQLite FTS5 (`porter unicode61`) + `hashed_tfidf` signed NumPy vectors | OpenAI-compat embeddings API (`dense_neural` BLOBs + RRF) |
| **Knowledge Galaxy** | Heuristic heading/tag concept extraction + mastery graph rendering | LLM-refined concept taxonomy & prerequisite edges |
| **Receipts & Audit** | Exact/fuzzy quote matcher (`difflib` + FTS) + rule-based quality linter | Grounded LLM generation + separate-model independent audit verdict |
| **Hint Ladder** | Explanation/quote template ladder stripping answer literals (`100%` offline) | Personalized LLM scaffolding prompts anchored to chunk & stem |
| **Misconception DNA** | Deterministic `(correct, confidence, hint, time)` classifier + bank rationales | LLM-generated distractor mental-model taxonomies per choice |
| **Adaptive Compass & Item Health** | Full EWMA ability, SM-2 spaced review, facility & discrimination checks (`100%` offline) | Optional AI explanation rewrite suggestions on flagged questions |

### 6.3 Critical Methodological Disclaimers

> [!NOTE]
> **Lexical Fallback Limitation (`hashed_tfidf` vs Neural Embeddings):** The offline `hashed_tfidf` indexer converts normalized unigrams/bigrams via signed feature hashing into fixed-dimension NumPy `float32` vectors. It accelerates exact/stemmed lexical overlap cleanly, **but is strictly a lexical bag-of-tokens approximation—not a substitute for dense neural semantic embeddings**. Synonymy (*"virtual memory thrashing"* vs *"excessive page swapping"*), cross-lingual phrasing, and deep conceptual paraphrase still depend on SQLite FTS5 query expansion or real embedding endpoints (`dense_neural`). Mixing vectors across differing `provider`, `model`, `dimensions`, or `vector_kind` rows is strictly prohibited.

> [!IMPORTANT]
> **Educational Heuristics vs Psychometric Validation:** Parameters stored in `student_concept_mastery` (`ability_estimate`, `mastery_score`), `student_review_schedule` (`interval_days`), and `question_item_stats` (`difficulty_estimate`, `discrimination_estimate`, `suspected_miskey`) are **transparent instructional heuristics calibrated for a single-user academic demonstration**, not validated Classical Test Theory (CTT) or Item Response Theory (IRT 1PL/2PL/3PL) psychometric estimates. Small sample cohorts (`attempt_count < 5`) explicitly withhold discrimination flags (`NULL`), and non-proctored demo profiles invalidate clinical high-stakes inference.

### 6.4 Key Engineering Risks & Open Design Decisions

1. **Test Contract Coupling on `table_counts()` & Schema Equality:** Existing [test_db.py](file:///C:/Users/ahaad/.gemini/antigravity/scratch/ai-quiz-generator/tests/test_db.py) strictly asserts exact 5-table sets; supplementary initialization must use a non-breaking migration seam and preserve `table_counts()` semantics or update test assertions atomically alongside Phase 1.
2. **File Parser Security & Size Limits:** Parsing malformed `.pdf`/`.docx`/`.xlsx` files risks memory spikes or XML bomb attacks; Phase 2 must enforce strict file size caps (e.g., `<= 10 MB`), MIME/extension validation, and `defusedxml`/safe ZIP extraction limits.
3. **Quiz Question Count Flexibility for Adaptive & Bank Containers:** `schemas.QuizPayload` currently requires `5 <= len(questions) <= 10`. Standalone `bank` import containers and short 3-question `adaptive` spaced-review drills require a dedicated `BankPayload` / `AdaptiveSessionPayload` contract so strict `5–10` exam constraints stay intact.
4. **Telemetry Noise in `time_seconds`:** Streamlit reruns occur server-side whenever users interact with widgets; tracking `question_entered_at` cleanly per active question in `st.session_state` with upper clamping (`max 300s` per item unless resumed) avoids skewed averages when learners step away from the browser tab.
5. **Unresolved Decisions Prior to Phase 1 Implementation:**
   - Decide exact `pip` addition scope (`pypdf`, `python-docx`, `openpyxl`) vs strict stdlib-only document formats before Phase 2.
   - Decide whether existing `seed_db.py --reset` rebuilds all 17 tables (`5` core + `12` supplementary + FTS5) by default and seeds sample Knowledge Galaxy notes + diagnostic records.
