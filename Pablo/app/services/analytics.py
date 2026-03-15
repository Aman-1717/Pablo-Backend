from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    ContentChunk,
    QuizQuestion,
    SourceDocument,
    StudentAnswer,
    StudentProfile,
    StudentTopicProgress,
)
from app.schemas import Difficulty
from app.services.adaptive import mastery_to_difficulty


def update_topic_progress(
    db: Session,
    *,
    student_id: str,
    subject: str,
    topic: str,
    answered_correctly: bool,
    difficulty: Difficulty,
) -> StudentTopicProgress:
    progress = db.scalar(
        select(StudentTopicProgress).where(
            StudentTopicProgress.student_id == student_id,
            StudentTopicProgress.topic == topic,
        )
    )
    if not progress:
        progress = StudentTopicProgress(
            student_id=student_id,
            subject=subject,
            topic=topic,
            attempts=0,
            correct_answers=0,
            mastery_score=50,
            recommended_difficulty=Difficulty.easy.value,
        )
        db.add(progress)

    progress.attempts += 1
    if answered_correctly:
        progress.correct_answers += 1

    delta = 12 if answered_correctly else -10
    if answered_correctly and difficulty == Difficulty.easy:
        delta += 2
    if not answered_correctly and difficulty == Difficulty.hard:
        delta -= 4

    progress.mastery_score = max(0, min(100, progress.mastery_score + delta))
    progress.recommended_difficulty = mastery_to_difficulty(
        progress.mastery_score, progress.accuracy, progress.attempts
    ).value
    return progress


def dashboard_stats(db: Session) -> dict:
    def grouped(stmt, key_name: str) -> dict[str, int]:
        rows = db.execute(stmt).all()
        return {str(getattr(row, key_name)): int(row.count) for row in rows}

    return {
        "total_sources": int(db.scalar(select(func.count()).select_from(SourceDocument)) or 0),
        "total_chunks": int(db.scalar(select(func.count()).select_from(ContentChunk)) or 0),
        "total_questions": int(db.scalar(select(func.count()).select_from(QuizQuestion)) or 0),
        "total_students": int(db.scalar(select(func.count()).select_from(StudentProfile)) or 0),
        "total_answers": int(db.scalar(select(func.count()).select_from(StudentAnswer)) or 0),
        "question_type_distribution": grouped(
            select(QuizQuestion.question_type.label("label"), func.count().label("count")).group_by(
                QuizQuestion.question_type
            ),
            "label",
        ),
        "difficulty_distribution": grouped(
            select(QuizQuestion.difficulty.label("label"), func.count().label("count")).group_by(
                QuizQuestion.difficulty
            ),
            "label",
        ),
        "subject_distribution": grouped(
            select(SourceDocument.subject.label("label"), func.count().label("count")).group_by(
                SourceDocument.subject
            ),
            "label",
        ),
        "topic_distribution": grouped(
            select(SourceDocument.topic.label("label"), func.count().label("count")).group_by(
                SourceDocument.topic
            ),
            "label",
        ),
    }


def source_detail(db: Session, source_id: str) -> dict | None:
    source = (
        db.execute(
            select(SourceDocument)
            .options(joinedload(SourceDocument.chunks).joinedload(ContentChunk.questions))
            .where(SourceDocument.source_id == source_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if not source:
        return None

    chunks = sorted(source.chunks, key=lambda chunk: chunk.position)
    return {
        "source_id": source.source_id,
        "filename": source.filename,
        "grade": source.grade,
        "subject": source.subject,
        "topic": source.topic,
        "chunk_count": len(chunks),
        "question_count": sum(len(chunk.questions) for chunk in chunks),
        "chunks": [
            {
                "chunk_id": chunk.chunk_id,
                "position": chunk.position,
                "text_preview": chunk.text[:220] + ("..." if len(chunk.text) > 220 else ""),
                "token_estimate": chunk.token_estimate,
                "question_count": len(chunk.questions),
            }
            for chunk in chunks
        ],
    }


def student_history(db: Session, student_id: str, limit: int = 10) -> list[dict]:
    answers = db.scalars(
        select(StudentAnswer)
        .options(joinedload(StudentAnswer.question).joinedload(QuizQuestion.chunk).joinedload(ContentChunk.source_document))
        .where(StudentAnswer.student_id == student_id)
        .order_by(StudentAnswer.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "answer_id": answer.id,
            "question_id": answer.question_id,
            "question": answer.question.question_text,
            "selected_answer": answer.selected_answer,
            "correct_answer": answer.question.answer,
            "is_correct": answer.is_correct,
            "subject": answer.question.chunk.source_document.subject,
            "topic": answer.question.chunk.source_document.topic,
            "previous_difficulty": answer.previous_difficulty,
            "next_difficulty": answer.next_difficulty,
            "created_at": answer.created_at.isoformat(),
        }
        for answer in answers
    ]


def topic_progress_list(db: Session, student_id: str) -> list[dict]:
    progresses = db.scalars(
        select(StudentTopicProgress)
        .where(StudentTopicProgress.student_id == student_id)
        .order_by(StudentTopicProgress.mastery_score.asc(), StudentTopicProgress.updated_at.desc())
    ).all()
    return [
        {
            "subject": progress.subject,
            "topic": progress.topic,
            "attempts": progress.attempts,
            "correct_answers": progress.correct_answers,
            "accuracy": progress.accuracy,
            "mastery_score": progress.mastery_score,
            "recommended_difficulty": progress.recommended_difficulty,
            "updated_at": progress.updated_at.isoformat(),
        }
        for progress in progresses
    ]


def student_recommendation(db: Session, student_id: str) -> dict:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == student_id))
    progresses = db.scalars(
        select(StudentTopicProgress)
        .where(StudentTopicProgress.student_id == student_id)
        .order_by(StudentTopicProgress.mastery_score.asc(), StudentTopicProgress.updated_at.desc())
    ).all()

    if progresses:
        weakest = progresses[0]
        return {
            "student_id": student_id,
            "recommended_topic": weakest.topic,
            "recommended_subject": weakest.subject,
            "recommended_difficulty": weakest.recommended_difficulty,
            "reason": (
                f"Focus on {weakest.topic}: mastery score {weakest.mastery_score}/100 "
                f"with {weakest.accuracy}% accuracy across {weakest.attempts} attempts."
            ),
        }

    fallback_difficulty = profile.current_difficulty if profile else Difficulty.easy.value
    return {
        "student_id": student_id,
        "recommended_topic": profile.last_topic if profile else None,
        "recommended_subject": None,
        "recommended_difficulty": fallback_difficulty,
        "reason": "Not enough history yet. Start with available easy questions and build a profile.",
    }


def student_dashboard(db: Session, student_id: str, history_limit: int = 8) -> dict:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == student_id))
    return {
        "profile": {
            "student_id": profile.student_id,
            "current_difficulty": profile.current_difficulty,
            "correct_streak": profile.correct_streak,
            "incorrect_streak": profile.incorrect_streak,
            "last_topic": profile.last_topic,
        }
        if profile
        else None,
        "recommendation": student_recommendation(db, student_id),
        "topic_progress": topic_progress_list(db, student_id),
        "recent_history": student_history(db, student_id, limit=history_limit),
    }