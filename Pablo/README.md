## Peblo Mini Content Ingestion + Adaptive Quiz Engine

This repository contains a full-stack prototype for the Peblo backend engineer challenge. It ingests educational PDFs, extracts and chunks content, stores it in SQLite, generates traceable quiz questions using an LLM or deterministic fallback heuristics, serves quizzes through JSON APIs, and adapts quiz difficulty from student performance.

The prototype is designed to be submission-ready: it includes backend code, a dynamic dashboard frontend, tests, example outputs, a `.env.example`, and a demo helper script.

## Tech stack

- Python + FastAPI
- SQLite + SQLAlchemy
- `pypdf` for PDF extraction
- OpenAI-compatible LLM integration with fallback generation
- Vanilla HTML/CSS/JS frontend served by FastAPI

## Features

- `POST /ingest` uploads and parses a PDF
- `POST /seed-samples` seeds demo content aligned to the assignment topics
- `POST /generate-quiz` generates MCQ, True/False, and Fill-in-the-blank questions
- `GET /quiz` retrieves questions by topic, subject, and difficulty
- `POST /submit-answer` stores answers and updates adaptive difficulty
- `GET /students/{student_id}` returns the student difficulty profile
- `GET /dashboard/stats` exposes platform KPIs and content distributions
- `GET /sources/{source_id}/details` exposes chunk previews and source traceability
- `GET /students/{student_id}/history` returns answer history with source context
- `GET /students/{student_id}/recommendations` suggests the next topic/difficulty
- `GET /students/{student_id}/dashboard` aggregates profile, mastery, history, and recommendations
- Dynamic frontend dashboard for ingestion, source browsing, quiz generation, adaptive play, and analytics

## Repository structure

- `app/` FastAPI app, models, schemas, and services
- `static/` lightweight frontend served by the backend
- `tests/` API tests covering generation and adaptive difficulty
- `samples/` example extracted chunks and generated questions
- `scripts/demo_flow.py` CLI walkthrough for demoing the system

## Architecture

1. **Ingestion layer**
   - Extracts text from PDFs with `pypdf`
   - Cleans whitespace and chunks text with overlap
   - Stores sources and chunks with stable IDs
2. **Quiz generation layer**
   - Uses an LLM when `LLM_API_KEY` is configured
   - Falls back to deterministic cloze/question heuristics otherwise
   - Persists questions with `source_chunk_id` for traceability
3. **Adaptive engine**
   - Tracks each student profile
   - Tracks topic-level mastery and answer history
   - Correct answer: increase difficulty one level
   - Incorrect answer: decrease difficulty one level
   - Recommends next topic/difficulty from weakest mastery area
4. **Presentation layer**
   - FastAPI JSON API
   - Dynamic dashboard web UI at `/`

## Data flow

1. PDF upload hits `POST /ingest`
2. Text is extracted, cleaned, and chunked
3. Source documents and chunks are persisted in SQLite
4. `POST /generate-quiz` generates traceable questions per chunk
5. `GET /quiz` returns questions filtered by topic/subject/difficulty
6. `POST /submit-answer` records performance and updates the student profile
7. Analytics endpoints summarize content coverage and student mastery for the dashboard

## Data model

- `source_documents`: uploaded/seeded sources
- `content_chunks`: chunked educational content
- `quiz_questions`: generated questions with answers and source chunk IDs
- `student_answers`: answer history
- `student_profiles`: adaptive difficulty state
- `student_topic_progress`: topic-level mastery score and recommendation state

## Final-year project highlights

- end-to-end PDF ingestion to quiz generation pipeline
- adaptive student quiz flow with personalized next-question difficulty
- student dashboard with recent answers, recommendations, and mastery bars
- source browser with chunk previews for question traceability
- KPI cards and content distributions for demo-friendly analytics

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:
   - `python -m pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and configure values.
4. Start the app:
   - `python -m uvicorn app.main:app --reload`
5. Open `http://127.0.0.1:8000`

## Environment variables

- `LLM_API_KEY=` optional, enables OpenAI generation
- `LLM_MODEL=gpt-4.1-mini`
- `DATABASE_URL=sqlite:///./peblo.db`
- `CHUNK_SIZE_WORDS=120`
- `CHUNK_OVERLAP_WORDS=24`
- `ALLOW_FALLBACK_GENERATION=true`

## API usage

### Ingest a PDF

- `POST /ingest`
- multipart form fields: `file`, optional `grade`, `subject`, `topic`

- PowerShell example:
  - `curl.exe -X POST http://127.0.0.1:8000/ingest -F "file=@peblo_pdf_grade1_math_numbers.pdf" -F "grade=1" -F "subject=Math" -F "topic=Numbers, Counting and Shapes"`

### Generate quiz

- `POST /generate-quiz`
- sample JSON:
  - `{ "topic": "Shapes", "subject": "Math", "difficulty": "easy", "questions_per_chunk": 3, "max_chunks": 5 }`

### Retrieve quiz

- `GET /quiz?topic=Shapes&student_id=S001`

### Submit answer

- `POST /submit-answer`
- sample JSON:
  - `{ "student_id": "S001", "question_id": "Q_...", "selected_answer": "3" }`

### Analytics and recommendations

- `GET /dashboard/stats`
- `GET /sources/{source_id}/details`
- `GET /students/{student_id}/history`
- `GET /students/{student_id}/recommendations`
- `GET /students/{student_id}/dashboard`

## Demo flow

1. Start the server.
2. Call `POST /seed-samples` or use the UI button.
3. Call `POST /generate-quiz` for a topic.
4. Fetch questions with `GET /quiz`.
5. Submit answers and inspect adaptive changes with `GET /students/{student_id}`.
6. Open the dashboard to show recommendations, topic mastery, and answer history.

### Automated demo helper

- Seeded demo flow:
  - `python scripts/demo_flow.py --topic Shapes`
- Real PDF ingest flow:
  - `python scripts/demo_flow.py --pdf peblo_pdf_grade1_math_numbers.pdf --grade 1 --subject Math --topic-meta "Numbers, Counting and Shapes" --topic Shapes`

The script will:
- verify health
- seed samples or ingest a real PDF
- generate quiz questions
- fetch a quiz for a student
- submit an answer
- print the updated student profile

## Demo video checklist

For the Loom walkthrough, show:

1. `.env.example` and project structure
2. server startup
3. PDF ingestion or seeded sample ingestion
4. generated chunks/questions in the API response or DB
5. `GET /quiz` returning student-facing questions
6. `POST /submit-answer` updating difficulty
7. dashboard analytics (`/dashboard/stats`, student dashboard endpoints)
8. dynamic UI flow from `/`

## Testing

- Run `python -m pytest -q`
- Coverage includes generation flow, adaptive difficulty, analytics endpoints, recommendations, and source-detail APIs

## Sample outputs

- `samples/extracted_content.json`
- `samples/generated_quiz.json`

## Notes

- If an LLM key is not configured, the system still works using the fallback generator.
- The `seed-samples` endpoint makes local demos easy even if the original PDFs are not checked into the repo.
- No secrets are stored in the repository.
- Timestamps are stored using timezone-aware UTC defaults.
