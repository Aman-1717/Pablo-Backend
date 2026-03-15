import json
import random
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ContentChunk, QuizQuestion
from app.schemas import Difficulty, QuestionType, QuizQuestionPayload

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "can",
    "for",
    "from",
    "has",
    "have",
    "in",
    "is",
    "of",
    "or",
    "that",
    "the",
    "their",
    "to",
    "with",
}
COMMON_TERMS = [
    "circle",
    "triangle",
    "square",
    "rectangle",
    "leaf",
    "root",
    "oxygen",
    "children",
    "goes",
    "quick",
    "joyful",
    "cold",
]
QUIZ_MARKERS = ("answer:", "(mcq)", "(fill)", "(true/false)")


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text)
    cleaned: list[str] = []
    for part in parts:
        sentence = _normalize_whitespace(part).strip(" -")
        if not sentence:
            continue
        lowered = sentence.lower()
        if any(marker in lowered for marker in QUIZ_MARKERS):
            continue
        if re.match(r"^[A-D]\.\s*", sentence):
            continue
        if len(re.findall(r"[A-Za-z0-9]+", sentence)) < 4:
            continue
        cleaned.append(sentence)
    return cleaned


def _candidate_terms(sentence: str) -> list[str]:
    terms = re.findall(r"[A-Za-z0-9-]+", sentence)
    ranked = [t for t in terms if t.lower() not in STOPWORDS and len(t) > 1]
    return ranked or terms or [sentence]


def _pick_answer(sentence: str) -> str:
    numeric = re.findall(r"\b\d+\b", sentence)
    if numeric:
        return numeric[-1]
    candidates = _candidate_terms(sentence)
    return sorted(candidates, key=len, reverse=True)[0]


def _replace_first(sentence: str, answer: str, replacement: str) -> str:
    return re.sub(re.escape(answer), replacement, sentence, count=1, flags=re.IGNORECASE)


def _resolve_mcq_answer(answer: str, options: list[str]) -> str:
    cleaned = _normalize_whitespace(answer).strip(". ")
    labels = {"a": 0, "b": 1, "c": 2, "d": 3}
    idx = labels.get(cleaned.lower())
    if idx is not None and idx < len(options):
        return options[idx]
    for option in options:
        if option.lower() == cleaned.lower():
            return option
    return cleaned


def _extract_embedded_questions(
    chunk: ContentChunk,
    difficulty: Difficulty,
) -> list[QuizQuestionPayload]:
    text = _normalize_whitespace(chunk.text)
    if not text:
        return []

    extracted: list[tuple[int, QuizQuestionPayload]] = []
    next_item = r"(?=\s*(?:\d+\.\s*\(|$))"
    mcq_pattern = re.compile(
        rf"(?:^|\s)(?:\d+\.\s*)?\(MCQ\)\s*(?P<question>.+?)\s*A\.\s*(?P<a>.+?)\s*B\.\s*(?P<b>.+?)\s*C\.\s*(?P<c>.+?)\s*D\.\s*(?P<d>.+?)\s*Answer:\s*(?P<answer>.+?){next_item}",
        re.IGNORECASE,
    )
    tf_pattern = re.compile(
        rf"(?:^|\s)(?:\d+\.\s*)?\(True/False\)\s*(?P<question>.+?)\s*Answer:\s*(?P<answer>True|False){next_item}",
        re.IGNORECASE,
    )
    fill_pattern = re.compile(
        rf"(?:^|\s)(?:\d+\.\s*)?\(Fill\)\s*(?:Fill in the blank:\s*)?(?P<question>.+?)\s*Answer:\s*(?P<answer>.+?){next_item}",
        re.IGNORECASE,
    )

    for match in mcq_pattern.finditer(text):
        options = [_normalize_whitespace(match.group(key)).strip(". ") for key in ("a", "b", "c", "d")]
        extracted.append(
            (
                match.start(),
                QuizQuestionPayload(
                    question=_normalize_whitespace(match.group("question")).strip(),
                    type=QuestionType.mcq,
                    options=options,
                    answer=_resolve_mcq_answer(match.group("answer"), options),
                    difficulty=difficulty,
                    explanation="Extracted directly from structured quiz content in the source PDF.",
                    source_chunk_id=chunk.chunk_id,
                ),
            )
        )

    for match in tf_pattern.finditer(text):
        statement = _normalize_whitespace(match.group("question")).strip()
        extracted.append(
            (
                match.start(),
                QuizQuestionPayload(
                    question=f"True or False: {statement}",
                    type=QuestionType.true_false,
                    options=["True", "False"],
                    answer=match.group("answer").title(),
                    difficulty=difficulty,
                    explanation="Extracted directly from structured quiz content in the source PDF.",
                    source_chunk_id=chunk.chunk_id,
                ),
            )
        )

    for match in fill_pattern.finditer(text):
        prompt = _normalize_whitespace(match.group("question")).strip()
        if not prompt.lower().startswith("fill in the blank:"):
            prompt = f"Fill in the blank: {prompt}"
        extracted.append(
            (
                match.start(),
                QuizQuestionPayload(
                    question=prompt,
                    type=QuestionType.fill_blank,
                    options=None,
                    answer=_normalize_whitespace(match.group("answer")).strip(". "),
                    difficulty=difficulty,
                    explanation="Extracted directly from structured quiz content in the source PDF.",
                    source_chunk_id=chunk.chunk_id,
                ),
            )
        )

    return [item for _, item in sorted(extracted, key=lambda pair: pair[0])]


def _distractors(answer: str, chunk_text: str) -> list[str]:
    if answer.isdigit():
        base = int(answer)
        choices = {str(max(base - 1, 0)), str(base), str(base + 1), str(base + 2)}
        return list(choices)

    pool = [term for term in _candidate_terms(chunk_text) if term.lower() != answer.lower()]
    for term in COMMON_TERMS:
        if term.lower() != answer.lower():
            pool.append(term)
    unique: list[str] = []
    for item in pool:
        normalized = item.strip("., ")
        if normalized and normalized.lower() not in {u.lower() for u in unique}:
            unique.append(normalized)
        if len(unique) >= 8:
            break
    sample = unique[:3]
    options = sample + [answer]
    random.shuffle(options)
    while len(options) < 4:
        options.append(COMMON_TERMS[len(options)])
    return options[:4]


def _fallback_questions(
    chunk: ContentChunk,
    difficulty: Difficulty,
    count: int,
) -> list[QuizQuestionPayload]:
    questions = _extract_embedded_questions(chunk, difficulty)[:count]
    sentences = _split_sentences(chunk.text)
    if not sentences and not questions:
        sentences = [_normalize_whitespace(chunk.text)]
    if not sentences and questions:
        return questions[:count]

    existing_questions = {_normalize_question(item.question) for item in questions}
    types = [QuestionType.mcq, QuestionType.true_false, QuestionType.fill_blank]

    for idx in range(max(count * 3, len(sentences))):
        if len(questions) >= count:
            break
        sentence = sentences[idx % len(sentences)]
        q_type = types[(len(questions) + idx) % len(types)]
        answer = _pick_answer(sentence).strip("., ")
        blanked = _replace_first(sentence, answer, "____")

        if q_type == QuestionType.mcq:
            candidate = QuizQuestionPayload(
                question=f"Choose the correct answer: {blanked}",
                type=q_type,
                options=_distractors(answer, chunk.text),
                answer=answer,
                difficulty=difficulty,
                explanation="Generated from the source chunk using the fallback cloze strategy.",
                source_chunk_id=chunk.chunk_id,
            )
        elif q_type == QuestionType.true_false:
            statement = sentence
            truthy = True
            wrong_options = [o for o in _distractors(answer, chunk.text) if o.lower() != answer.lower()]
            if wrong_options and idx % 2 == 1:
                statement = _replace_first(sentence, answer, wrong_options[0])
                truthy = False
            candidate = QuizQuestionPayload(
                question=f"True or False: {statement}",
                type=q_type,
                options=["True", "False"],
                answer="True" if truthy else "False",
                difficulty=difficulty,
                explanation="Generated from a source sentence with optional answer perturbation.",
                source_chunk_id=chunk.chunk_id,
            )
        else:
            candidate = QuizQuestionPayload(
                question=f"Fill in the blank: {blanked}",
                type=q_type,
                options=None,
                answer=answer,
                difficulty=difficulty,
                explanation="Generated from a source sentence by blanking a key term.",
                source_chunk_id=chunk.chunk_id,
            )

        normalized = _normalize_question(candidate.question)
        if normalized in existing_questions:
            continue
        questions.append(candidate)
        existing_questions.add(normalized)

    return questions[:count]


def _generate_with_openai(
    chunk: ContentChunk,
    difficulty: Difficulty,
    count: int,
    settings: Settings,
) -> list[QuizQuestionPayload]:
    if not settings.llm_api_key:
        return []

    from openai import OpenAI

    client = OpenAI(api_key=settings.llm_api_key)
    prompt = {
        "task": "Generate traceable quiz questions from a learning content chunk.",
        "rules": [
            "Return strict JSON only with a top-level 'questions' array.",
            "Use only facts present in the chunk.",
            "Include a balanced mix of MCQ, TRUE_FALSE, and FILL_BLANK when possible.",
            "For MCQ, provide exactly 4 options and ensure the answer is one of them.",
            "Each question must include source_chunk_id.",
        ],
        "difficulty": difficulty.value,
        "count": count,
        "source_chunk_id": chunk.chunk_id,
        "chunk_text": chunk.text,
    }
    response = client.chat.completions.create(
        model=settings.llm_model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": "You generate educational quiz questions in JSON."},
            {"role": "user", "content": json.dumps(prompt)},
        ],
    )
    raw = response.choices[0].message.content or "{}"
    parsed = json.loads(raw)
    items = parsed.get("questions", [])
    return [QuizQuestionPayload.model_validate(item) for item in items]


def _normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def create_questions_for_chunk(
    db: Session,
    *,
    chunk: ContentChunk,
    difficulty: Difficulty,
    count: int,
    force_regenerate: bool,
    settings: Settings,
) -> list[QuizQuestion]:
    if not force_regenerate:
        existing = db.scalars(
            select(QuizQuestion).where(
                QuizQuestion.source_chunk_id == chunk.chunk_id,
                QuizQuestion.difficulty == difficulty.value,
            )
        ).all()
        if existing:
            return existing

    generated: list[tuple[QuizQuestionPayload, str]] = []
    try:
        llm_generated = _generate_with_openai(chunk, difficulty, count, settings)
        generated.extend((item, "llm") for item in llm_generated[:count])
    except Exception:
        generated = []

    if len(generated) < count and settings.allow_fallback_generation:
        existing_generated = {_normalize_question(item.question) for item, _ in generated}
        fallback_questions = _fallback_questions(chunk, difficulty, count)
        for item in fallback_questions:
            normalized = _normalize_question(item.question)
            if normalized in existing_generated:
                continue
            generated.append((item, "fallback"))
            existing_generated.add(normalized)
            if len(generated) >= count:
                break

    existing_texts = {
        (question.source_chunk_id, question.difficulty, _normalize_question(question.question_text))
        for question in db.scalars(select(QuizQuestion)).all()
    }
    created: list[QuizQuestion] = []
    for item, generator in generated:
        normalized = (
            item.source_chunk_id,
            item.difficulty.value,
            _normalize_question(item.question),
        )
        if normalized in existing_texts:
            continue
        record = QuizQuestion(
            question_id=f"Q_{uuid.uuid4().hex[:10].upper()}",
            source_chunk_id=item.source_chunk_id,
            question_text=item.question,
            question_type=item.type.value,
            options_json=json.dumps(item.options) if item.options else None,
            answer=item.answer,
            difficulty=item.difficulty.value,
            explanation=item.explanation,
            metadata_json=json.dumps({"generator": generator}),
        )
        db.add(record)
        created.append(record)
        existing_texts.add(normalized)

    db.commit()
    for record in created:
        db.refresh(record)
    return created


def question_to_payload(question: QuizQuestion) -> dict[str, Any]:
    return {
        "question_id": question.question_id,
        "question": question.question_text,
        "type": question.question_type,
        "options": json.loads(question.options_json) if question.options_json else None,
        "answer": question.answer,
        "difficulty": question.difficulty,
        "explanation": question.explanation,
        "source_chunk_id": question.source_chunk_id,
    }
