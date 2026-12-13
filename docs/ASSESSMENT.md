# AI-POWERED QUIZ GENERATOR
## AI-ASSISTED SOFTWARE ENGINEERING ASSESSMENT

- **Difficulty Level:** BASICS TO INTERMEDIATE
- **Duration:** 150 Minutes

---

## Development Approach
Use GitHub Copilot, Claude Code, ChatGPT, Gemini or VS Code Chat. Build the solution primarily through prompting and AI-assisted development. You must review, run and test the generated code; do not submit code that you cannot explain.

## Technology Stack
- **Mandatory:** Python 3.10+, Streamlit, SQLite, Python Virtual Environment, Git and GitHub
- **AI Tools Allowed:** GitHub Copilot, Claude Code, ChatGPT, Gemini, VS Code Chat
- **LLM Integration:**
  - Use an instructor-provided model endpoint / API key if available.
  - Keep API configuration in environment variables.
  - If an API is not available, implement a clearly labelled mock-response mode so that the application remains testable.
  - Never hard-code or commit API keys.

## Business Scenario
Faculty members need short quizzes for classroom revision. Creating questions manually for every topic takes time, and generated questions must follow a consistent format so that they can be displayed and evaluated by an application. You have been asked to build an AI Quiz Generator for undergraduate students.

## Objective
Build a Streamlit application that accepts a subject and topic, generates multiple-choice questions (MCQs), validates the response structure and allows a student to attempt the quiz.

## Database Requirements
Create database: `quiz_app.db`

Create tables:
1. `quizzes` (`quiz_id`, `subject`, `topic`, `difficulty`, `created_at`)
2. `questions` (`question_id`, `quiz_id`, `question_text`, `option_a`, `option_b`, `option_c`, `option_d`, `correct_option`, `explanation`)

## Functional Requirements
- **FEATURE 1 — Generate Quiz:** Accept subject, topic, difficulty (`Easy` / `Medium`) and number of questions (`5` to `10`).
- **FEATURE 2 — Structured MCQ Output:** Generate questions in a predictable JSON structure with question, four options, correct answer and a short explanation. Use Pydantic or equivalent validation.
- **FEATURE 3 — Take Quiz:** Display one question at a time or a list of questions and allow the student to select answers.
- **FEATURE 4 — Score Calculation:** Calculate the score, percentage and number of correct / incorrect answers.
- **FEATURE 5 — Save and Review:** Store quiz questions and attempt results in SQLite. Display previous quiz attempts and explanations.

## Sample Test Data
Create quizzes for **Python basics**, **SQL fundamentals**, **Data Structures**, **Operating Systems**, and **LLM Fundamentals**. Test both **Easy** and **Medium** difficulty.

## Expected Workflow
1. Step 1: Requirement Analysis
2. Step 2: Prompt and Solution Design
3. Step 3: Database / Knowledge Design
4. Step 4: Application Generation
5. Step 5: Testing and Improvement
6. Step 6: Documentation
7. Step 7: Git Operations

## Submission Guidelines
1. **Prompt History:** Prompt 1 (Requirement Analysis), Prompt 2 (System Prompt / Agent Instruction Design), Prompt 3 (Database or Knowledge-Base Design), Prompt 4 (Application and Feature Generation), Prompt 5 (Testing, Debugging and Improvement).
2. **Documentation Requirements (`PROJECT_REPORT.md`):** 1. Problem Statement, 2. Features Implemented, 3. Application Architecture / Workflow, 4. Database or Knowledge-Base Design, 5. Screenshots, 6. Prompts Used, 7. Testing Performed, 8. Limitations and Improvements, 9. Learning Outcomes.
3. **Screenshot Evidence Required:** Quiz database and tables created; quiz generated; valid structured question displayed; quiz submitted with score; previous attempt / review screen (plus validation/error handling).
4. **Code & Repository:** All source code + config files, `requirements.txt`, `README.md`, no API keys/secrets committed to Git, sample data / setup script included.

## Evaluation Criteria (100 Marks)
- **Prompt Engineering (25 Marks):** Requirement/Role Definition (5), System Prompt/Workflow/Schema Design (5), Code Generation (10), Testing & Improvement (5)
- **Database / Knowledge Design (15 Marks):** Creation (5), Schema/Data Organisation (5), Data Storage, Retrieval & Validation (5)
- **Working Application (30 Marks):** Main Input/Request (10), Core Processing/AI (5), Results/Records View (5), Summary/Tool/Workflow (5), Validation/Error Handling/Safety (5)
- **Documentation (20 Marks):** Project Report (10), README and Setup Instructions (10)
- **Screenshot Evidence (10 Marks):** All Required Screenshots Submitted (10)
