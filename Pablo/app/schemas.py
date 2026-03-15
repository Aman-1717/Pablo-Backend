from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Difficulty(str, Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class QuestionType(str, Enum):
    mcq = "MCQ"
    true_false = "TRUE_FALSE"
    fill_blank = "FILL_BLANK"


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_id: str
    filename: str
    grade: int
    subject: str
    topic: str


class IngestResponse(BaseModel):
    source_id: str
    filename: str
    grade: int
    subject: str
    topic: str
    chunk_count: int


class GenerateQuizRequest(BaseModel):
    source_id: str | None = None
    topic: str | None = None
    subject: str | None = None
    difficulty: Difficulty = Difficulty.easy
    questions_per_chunk: int = Field(default=3, ge=1, le=6)
    max_chunks: int = Field(default=10, ge=1, le=25)
    force_regenerate: bool = False


class QuizQuestionPayload(BaseModel):
    question: str
    type: QuestionType
    options: list[str] | None = None
    answer: str
    difficulty: Difficulty
    explanation: str | None = None
    source_chunk_id: str


class QuizQuestionOut(QuizQuestionPayload):
    question_id: str


class QuizQuestionPublicOut(BaseModel):
    question_id: str
    question: str
    type: QuestionType
    options: list[str] | None = None
    difficulty: Difficulty
    explanation: str | None = None
    source_chunk_id: str


class SubmitAnswerRequest(BaseModel):
    student_id: str
    question_id: str
    selected_answer: str


class SubmitAnswerResponse(BaseModel):
    student_id: str
    question_id: str
    is_correct: bool
    correct_answer: str
    previous_difficulty: Difficulty
    next_difficulty: Difficulty


class StudentProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    student_id: str
    current_difficulty: Difficulty
    correct_streak: int
    incorrect_streak: int
    last_topic: str | None = None


class ChunkPreviewOut(BaseModel):
    chunk_id: str
    position: int
    text_preview: str
    token_estimate: int
    question_count: int


class SourceDetailOut(BaseModel):
    source_id: str
    filename: str
    grade: int
    subject: str
    topic: str
    chunk_count: int
    question_count: int
    chunks: list[ChunkPreviewOut]


class DashboardStatsOut(BaseModel):
    total_sources: int
    total_chunks: int
    total_questions: int
    total_students: int
    total_answers: int
    question_type_distribution: dict[str, int]
    difficulty_distribution: dict[str, int]
    subject_distribution: dict[str, int]
    topic_distribution: dict[str, int]


class AnswerHistoryItemOut(BaseModel):
    answer_id: int
    question_id: str
    question: str
    selected_answer: str
    correct_answer: str
    is_correct: bool
    subject: str
    topic: str
    previous_difficulty: Difficulty
    next_difficulty: Difficulty
    created_at: str


class TopicProgressOut(BaseModel):
    subject: str
    topic: str
    attempts: int
    correct_answers: int
    accuracy: float
    mastery_score: int
    recommended_difficulty: Difficulty
    updated_at: str


class RecommendationOut(BaseModel):
    student_id: str
    recommended_topic: str | None = None
    recommended_subject: str | None = None
    recommended_difficulty: Difficulty
    reason: str


class StudentDashboardOut(BaseModel):
    profile: StudentProfileOut | None = None
    recommendation: RecommendationOut
    topic_progress: list[TopicProgressOut]
    recent_history: list[AnswerHistoryItemOut]


class SeedResponse(BaseModel):
    sources_created: int
    questions_created: int
