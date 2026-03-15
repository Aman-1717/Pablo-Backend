from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db, init_db
from app.models import ContentChunk, QuizQuestion, SourceDocument, StudentAnswer, StudentProfile
from app.sample_content import SAMPLE_SOURCES
from app.schemas import (
    AnswerHistoryItemOut,
    DashboardStatsOut,
    Difficulty,
    GenerateQuizRequest,
    IngestResponse,
    RecommendationOut,
    QuizQuestionPublicOut,
    QuizQuestionOut,
    SeedResponse,
    SourceDetailOut,
    SourceOut,
    StudentDashboardOut,
    StudentProfileOut,
    SubmitAnswerRequest,
    SubmitAnswerResponse,
)
from app.services.adaptive import next_difficulty
from app.services.analytics import (
    dashboard_stats,
    source_detail,
    student_dashboard,
    student_history,
    student_recommendation,
    update_topic_progress,
)
from app.services.ingestion import ingest_pdf, ingest_text
from app.services.quiz_generation import create_questions_for_chunk, question_to_payload

STATIC_DIR = Path("static")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=get_settings().app_name, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/sources", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db)) -> list[SourceDocument]:
    return db.scalars(select(SourceDocument).order_by(SourceDocument.created_at.desc())).all()


@app.get("/sources/{source_id}/details", response_model=SourceDetailOut)
def get_source_details(source_id: str, db: Session = Depends(get_db)) -> dict:
    details = source_detail(db, source_id)
    if not details:
        raise HTTPException(status_code=404, detail="Source not found.")
    return details


@app.get("/dashboard/stats", response_model=DashboardStatsOut)
def get_dashboard_stats(db: Session = Depends(get_db)) -> dict:
    return dashboard_stats(db)


@app.post("/seed-samples", response_model=SeedResponse)
def seed_samples(db: Session = Depends(get_db)) -> SeedResponse:
    settings = get_settings()
    created = 0
    questions_created = 0
    for sample in SAMPLE_SOURCES:
        existing = db.scalar(
            select(SourceDocument).where(SourceDocument.filename == sample["filename"])
        )
        if existing:
            continue
        source = ingest_text(
            db,
            filename=sample["filename"],
            raw_text=sample["text"],
            grade=sample["grade"],
            subject=sample["subject"],
            topic=sample["topic"],
            settings=settings,
        )
        created += 1
        chunks = db.scalars(
            select(ContentChunk).where(ContentChunk.source_document_id == source.id)
        ).all()
        for chunk in chunks:
            questions_created += len(
                create_questions_for_chunk(
                    db,
                    chunk=chunk,
                    difficulty=Difficulty.easy,
                    count=3,
                    force_regenerate=False,
                    settings=settings,
                )
            )
    return SeedResponse(sources_created=created, questions_created=questions_created)


@app.post("/ingest", response_model=IngestResponse)
async def ingest(
    file: UploadFile = File(...),
    grade: int | None = Form(default=None, ge=1),
    subject: str | None = Form(default=None),
    topic: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> IngestResponse:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF uploads are supported.")
    source = ingest_pdf(
        db,
        filename=file.filename or "upload.pdf",
        file_bytes=await file.read(),
        grade=grade,
        subject=subject,
        topic=topic,
        settings=get_settings(),
    )
    chunks = db.scalars(select(ContentChunk).where(ContentChunk.source_document_id == source.id)).all()
    return IngestResponse(
        source_id=source.source_id,
        filename=source.filename,
        grade=source.grade,
        subject=source.subject,
        topic=source.topic,
        chunk_count=len(chunks),
    )


@app.post("/generate-quiz", response_model=list[QuizQuestionOut])
def generate_quiz(
    payload: GenerateQuizRequest,
    db: Session = Depends(get_db),
) -> list[dict]:
    chunk_query = (
        select(ContentChunk)
        .join(SourceDocument)
        .options(joinedload(ContentChunk.source_document))
    )
    if payload.source_id:
        chunk_query = chunk_query.where(SourceDocument.source_id == payload.source_id)
    if payload.topic:
        chunk_query = chunk_query.where(SourceDocument.topic.ilike(f"%{payload.topic}%"))
    if payload.subject:
        chunk_query = chunk_query.where(SourceDocument.subject.ilike(f"%{payload.subject}%"))
    chunks = db.scalars(
        chunk_query
        .order_by(SourceDocument.created_at.desc(), SourceDocument.source_id.desc(), ContentChunk.position)
        .limit(payload.max_chunks)
    ).all()
    if not chunks:
        detail = "No content chunks found for generation."
        if payload.source_id:
            source = db.scalar(select(SourceDocument).where(SourceDocument.source_id == payload.source_id))
            if source:
                filters: list[str] = []
                if payload.topic:
                    filters.append(f"topic '{payload.topic}'")
                if payload.subject:
                    filters.append(f"subject '{payload.subject}'")
                filter_text = f" for {' and '.join(filters)}" if filters else ""
                detail = (
                    f"No content chunks matched '{source.filename}'{filter_text}. "
                    "Clear the topic/subject filters or choose a matching source."
                )
        raise HTTPException(status_code=404, detail=detail)

    items: list[dict] = []
    settings = get_settings()
    for chunk in chunks:
        created = create_questions_for_chunk(
            db,
            chunk=chunk,
            difficulty=payload.difficulty,
            count=payload.questions_per_chunk,
            force_regenerate=payload.force_regenerate,
            settings=settings,
        )
        items.extend(question_to_payload(question) for question in created)
    return items


@app.get("/quiz", response_model=list[QuizQuestionPublicOut])
def get_quiz(
    topic: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    difficulty: Difficulty | None = Query(default=None),
    student_id: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
) -> list[dict]:
    explicit_difficulty = difficulty is not None
    chosen_difficulty = difficulty
    recommended_topic = None
    if student_id:
        recommendation = student_recommendation(db, student_id)
        recommended_topic = recommendation.get("recommended_topic")
        if not explicit_difficulty:
            chosen_difficulty = Difficulty(recommendation["recommended_difficulty"])

    if student_id and not explicit_difficulty and chosen_difficulty is None:
        profile = db.scalar(
            select(StudentProfile).where(StudentProfile.student_id == student_id)
        )
        chosen_difficulty = Difficulty(profile.current_difficulty) if profile else Difficulty.easy

    base_query = select(QuizQuestion).join(ContentChunk).join(SourceDocument)
    if not topic and recommended_topic:
        topic = recommended_topic
    if topic:
        base_query = base_query.where(SourceDocument.topic.ilike(f"%{topic}%"))
    if subject:
        base_query = base_query.where(SourceDocument.subject.ilike(f"%{subject}%"))

    query = base_query
    if chosen_difficulty:
        query = query.where(QuizQuestion.difficulty == chosen_difficulty.value)

    stable_order = [
        SourceDocument.topic,
        SourceDocument.source_id,
        ContentChunk.position,
        QuizQuestion.created_at,
        QuizQuestion.question_id,
    ]
    questions = db.scalars(query.order_by(*stable_order).limit(limit)).all()
    if not questions and not explicit_difficulty and chosen_difficulty is not None:
        questions = db.scalars(base_query.order_by(*stable_order).limit(limit)).all()

    return [
        {
            key: value
            for key, value in question_to_payload(question).items()
            if key != "answer"
        }
        for question in questions
    ]


@app.post("/submit-answer", response_model=SubmitAnswerResponse)
def submit_answer(
    payload: SubmitAnswerRequest,
    db: Session = Depends(get_db),
) -> SubmitAnswerResponse:
    question = db.scalar(
        select(QuizQuestion)
        .options(joinedload(QuizQuestion.chunk).joinedload(ContentChunk.source_document))
        .where(QuizQuestion.question_id == payload.question_id)
    )
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")

    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == payload.student_id))
    if not profile:
        profile = StudentProfile(student_id=payload.student_id, current_difficulty=Difficulty.easy.value)
        db.add(profile)
        db.flush()

    is_correct = payload.selected_answer.strip().lower() == question.answer.strip().lower()
    previous = Difficulty(profile.current_difficulty)
    nxt = next_difficulty(previous, is_correct)

    profile.current_difficulty = nxt.value
    profile.last_topic = question.chunk.source_document.topic
    if is_correct:
        profile.correct_streak += 1
        profile.incorrect_streak = 0
    else:
        profile.incorrect_streak += 1
        profile.correct_streak = 0

    db.add(
        StudentAnswer(
            student_id=payload.student_id,
            question_id=payload.question_id,
            selected_answer=payload.selected_answer,
            is_correct=is_correct,
            previous_difficulty=previous.value,
            next_difficulty=nxt.value,
        )
    )
    update_topic_progress(
        db,
        student_id=payload.student_id,
        subject=question.chunk.source_document.subject,
        topic=question.chunk.source_document.topic,
        answered_correctly=is_correct,
        difficulty=previous,
    )
    db.commit()
    return SubmitAnswerResponse(
        student_id=payload.student_id,
        question_id=payload.question_id,
        is_correct=is_correct,
        correct_answer=question.answer,
        previous_difficulty=previous,
        next_difficulty=nxt,
    )


@app.get("/students/{student_id}", response_model=StudentProfileOut)
def get_student(student_id: str, db: Session = Depends(get_db)) -> StudentProfile:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == student_id))
    if not profile:
        raise HTTPException(status_code=404, detail="Student profile not found.")
    return profile


@app.get("/students/{student_id}/history", response_model=list[AnswerHistoryItemOut])
def get_student_history(
    student_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[dict]:
    return student_history(db, student_id, limit=limit)


@app.get("/students/{student_id}/recommendations", response_model=RecommendationOut)
def get_student_recommendation(student_id: str, db: Session = Depends(get_db)) -> dict:
    return student_recommendation(db, student_id)


@app.get("/students/{student_id}/dashboard", response_model=StudentDashboardOut)
def get_student_dashboard(
    student_id: str,
    history_limit: int = Query(default=8, ge=1, le=25),
    db: Session = Depends(get_db),
) -> dict:
    return student_dashboard(db, student_id, history_limit=history_limit)
