import os
import json
from pathlib import Path

from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_peblo.db"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import QuizQuestion  # noqa: E402
from app.services import ingestion, quiz_generation  # noqa: E402


def setup_module() -> None:
    db_path = Path("test_peblo.db")
    if db_path.exists():
        db_path.unlink()
    Base.metadata.create_all(bind=engine)


def teardown_module() -> None:
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    db_path = Path("test_peblo.db")
    if db_path.exists():
        db_path.unlink()


client = TestClient(app)


def _find_source_id(sources: list[dict], keyword: str) -> str:
    match = next(
        (item["source_id"] for item in sources if keyword.lower() in item["topic"].lower()),
        None,
    )
    assert match is not None
    return match


def test_seed_generate_fetch_and_submit_flow() -> None:
    seed = client.post("/seed-samples")
    assert seed.status_code == 200
    assert seed.json()["sources_created"] >= 1

    generate = client.post(
        "/generate-quiz",
        json={"topic": "Shapes", "difficulty": "easy", "questions_per_chunk": 3},
    )
    assert generate.status_code == 200
    questions = generate.json()
    assert questions
    assert all(item["source_chunk_id"] for item in questions)
    answer_map = {item["question_id"]: item["answer"] for item in questions}

    quiz = client.get("/quiz", params={"topic": "Shapes", "student_id": "S001", "limit": 3})
    assert quiz.status_code == 200
    selected = quiz.json()[0]

    submit = client.post(
        "/submit-answer",
        json={
            "student_id": "S001",
            "question_id": selected["question_id"],
            "selected_answer": answer_map[selected["question_id"]],
        },
    )
    assert submit.status_code == 200
    assert submit.json()["is_correct"] is True
    assert submit.json()["next_difficulty"] in {"medium", "hard"}


def test_wrong_answer_decreases_difficulty() -> None:
    client.post("/seed-samples")
    quiz = client.get(
        "/quiz",
        params={"topic": "Grammar", "student_id": "S002", "difficulty": "medium", "limit": 1},
    )
    if not quiz.json():
        client.post(
            "/generate-quiz",
            json={"topic": "Grammar", "difficulty": "medium", "questions_per_chunk": 3},
        )
        quiz = client.get(
            "/quiz",
            params={"topic": "Grammar", "student_id": "S002", "difficulty": "medium", "limit": 1},
        )

    selected = quiz.json()[0]
    submit = client.post(
        "/submit-answer",
        json={
            "student_id": "S002",
            "question_id": selected["question_id"],
            "selected_answer": "definitely_wrong",
        },
    )
    assert submit.status_code == 200
    assert submit.json()["is_correct"] is False
    assert submit.json()["next_difficulty"] == "easy"


def test_dashboard_recommendation_and_source_details_flow() -> None:
    client.post("/seed-samples")

    sources = client.get("/sources")
    assert sources.status_code == 200
    source_items = sources.json()
    shapes_source_id = _find_source_id(source_items, "Shapes")
    grammar_source_id = _find_source_id(source_items, "Grammar")

    shapes_generate = client.post(
        "/generate-quiz",
        json={
            "source_id": shapes_source_id,
            "topic": "Shapes",
            "subject": "Math",
            "difficulty": "easy",
            "questions_per_chunk": 2,
            "max_chunks": 1,
        },
    )
    assert shapes_generate.status_code == 200
    shapes_questions = shapes_generate.json()
    assert shapes_questions
    shapes_answer_map = {item["question_id"]: item["answer"] for item in shapes_questions}

    grammar_generate = client.post(
        "/generate-quiz",
        json={
            "source_id": grammar_source_id,
            "topic": "Grammar",
            "subject": "English",
            "difficulty": "easy",
            "questions_per_chunk": 2,
            "max_chunks": 1,
        },
    )
    assert grammar_generate.status_code == 200
    grammar_questions = grammar_generate.json()
    assert grammar_questions
    grammar_ids = {item["question_id"] for item in grammar_questions}

    source_detail = client.get(f"/sources/{shapes_source_id}/details")
    assert source_detail.status_code == 200
    source_payload = source_detail.json()
    assert source_payload["source_id"] == shapes_source_id
    assert source_payload["chunk_count"] >= 1
    assert source_payload["question_count"] >= len(shapes_questions)
    assert source_payload["chunks"]

    student_id = "S_ANALYTICS_001"

    shapes_quiz = client.get(
        "/quiz",
        params={"topic": "Shapes", "student_id": student_id, "difficulty": "easy", "limit": 1},
    )
    assert shapes_quiz.status_code == 200
    selected_shapes = shapes_quiz.json()[0]
    correct_submit = client.post(
        "/submit-answer",
        json={
            "student_id": student_id,
            "question_id": selected_shapes["question_id"],
            "selected_answer": shapes_answer_map[selected_shapes["question_id"]],
        },
    )
    assert correct_submit.status_code == 200
    assert correct_submit.json()["is_correct"] is True

    grammar_quiz = client.get(
        "/quiz",
        params={"topic": "Grammar", "student_id": student_id, "difficulty": "easy", "limit": 1},
    )
    assert grammar_quiz.status_code == 200
    selected_grammar = grammar_quiz.json()[0]
    wrong_submit = client.post(
        "/submit-answer",
        json={
            "student_id": student_id,
            "question_id": selected_grammar["question_id"],
            "selected_answer": "definitely_wrong",
        },
    )
    assert wrong_submit.status_code == 200
    assert wrong_submit.json()["is_correct"] is False

    stats = client.get("/dashboard/stats")
    assert stats.status_code == 200
    stats_payload = stats.json()
    assert stats_payload["total_sources"] >= 3
    assert stats_payload["total_questions"] >= len(shapes_questions) + len(grammar_questions)
    assert stats_payload["total_students"] >= 1
    assert stats_payload["total_answers"] >= 2
    assert stats_payload["subject_distribution"]
    assert stats_payload["difficulty_distribution"]

    history = client.get(f"/students/{student_id}/history", params={"limit": 5})
    assert history.status_code == 200
    history_payload = history.json()
    assert len(history_payload) == 2
    assert {item["question_id"] for item in history_payload} == {
        selected_shapes["question_id"],
        selected_grammar["question_id"],
    }

    recommendation = client.get(f"/students/{student_id}/recommendations")
    assert recommendation.status_code == 200
    recommendation_payload = recommendation.json()
    assert recommendation_payload["student_id"] == student_id
    assert recommendation_payload["recommended_topic"]
    assert recommendation_payload["recommended_difficulty"] == "easy"

    dashboard = client.get(f"/students/{student_id}/dashboard", params={"history_limit": 5})
    assert dashboard.status_code == 200
    dashboard_payload = dashboard.json()
    assert dashboard_payload["profile"]["student_id"] == student_id
    assert len(dashboard_payload["recent_history"]) == 2
    assert len(dashboard_payload["topic_progress"]) == 2
    assert any(
        item["topic"] == recommendation_payload["recommended_topic"]
        for item in dashboard_payload["topic_progress"]
    )

    adaptive_quiz = client.get("/quiz", params={"student_id": student_id, "limit": 2})
    assert adaptive_quiz.status_code == 200
    adaptive_payload = adaptive_quiz.json()
    assert adaptive_payload
    assert all(item["question_id"] in grammar_ids for item in adaptive_payload)


def test_quiz_topic_fetch_falls_back_when_adaptive_difficulty_has_no_matches() -> None:
    client.post("/seed-samples")

    generated = client.post(
        "/generate-quiz",
        json={"topic": "Shapes", "difficulty": "easy", "questions_per_chunk": 3, "max_chunks": 1},
    )
    assert generated.status_code == 200
    generated_payload = generated.json()
    assert generated_payload
    answer_map = {item["question_id"]: item["answer"] for item in generated_payload}

    student_id = "S_TOPIC_FALLBACK_001"
    first_quiz = client.get(
        "/quiz",
        params={"topic": "Shapes", "student_id": student_id, "difficulty": "easy", "limit": 1},
    )
    assert first_quiz.status_code == 200
    selected = first_quiz.json()[0]

    submit = client.post(
        "/submit-answer",
        json={
            "student_id": student_id,
            "question_id": selected["question_id"],
            "selected_answer": answer_map[selected["question_id"]],
        },
    )
    assert submit.status_code == 200
    assert submit.json()["next_difficulty"] in {"medium", "hard"}

    fallback_quiz = client.get(
        "/quiz",
        params={"topic": "Shapes", "student_id": student_id, "limit": 3},
    )
    assert fallback_quiz.status_code == 200
    fallback_payload = fallback_quiz.json()
    assert fallback_payload
    assert all(item["difficulty"] == "easy" for item in fallback_payload)


def test_quiz_fetch_is_stable_for_same_filters() -> None:
    client.post("/seed-samples")
    generated = client.post(
        "/generate-quiz",
        json={"topic": "Shapes", "difficulty": "easy", "questions_per_chunk": 3, "max_chunks": 1},
    )
    assert generated.status_code == 200

    first = client.get("/quiz", params={"topic": "Shapes", "difficulty": "easy", "limit": 3})
    second = client.get("/quiz", params={"topic": "Shapes", "difficulty": "easy", "limit": 3})

    assert first.status_code == 200
    assert second.status_code == 200
    assert [item["question_id"] for item in first.json()] == [item["question_id"] for item in second.json()]


def test_generate_quiz_falls_back_to_pdf_chunk_when_llm_fails(monkeypatch) -> None:
    client.post("/seed-samples")

    def broken_llm(*args, **kwargs):
        raise RuntimeError("LLM unavailable")

    monkeypatch.setattr(quiz_generation, "_generate_with_openai", broken_llm)

    generated = client.post(
        "/generate-quiz",
        json={
            "topic": "Shapes",
            "difficulty": "hard",
            "questions_per_chunk": 2,
            "max_chunks": 1,
            "force_regenerate": True,
        },
    )
    assert generated.status_code == 200
    payload = generated.json()
    assert len(payload) == 2
    assert all(item["source_chunk_id"].startswith("SRC_") for item in payload)

    with SessionLocal() as db:
        stored_questions = (
            db.query(QuizQuestion)
            .filter(QuizQuestion.question_id.in_([item["question_id"] for item in payload]))
            .all()
        )

    assert len(stored_questions) == 2
    assert all(json.loads(item.metadata_json or "{}").get("generator") == "fallback" for item in stored_questions)


def test_generate_quiz_extracts_questions_from_quiz_style_pdf_text(monkeypatch) -> None:
    worksheet_text = (
        "Peblo Sample Content – Grade 1 Mathematics Topic: Numbers, Counting and Shapes "
        "1. (MCQ) How many sides does a triangle have? A. 2 B. 3 C. 4 D. 5 Answer: 3 "
        "2. (True/False) The number 15 is greater than 12. Answer: True "
        "3. (Fill) Fill in the blank: 5 + 5 = ____. Answer: 10"
    )
    monkeypatch.setattr(ingestion, "extract_text_from_pdf", lambda _: worksheet_text)
    monkeypatch.setattr(quiz_generation, "_generate_with_openai", lambda *args, **kwargs: [])

    ingest_response = client.post(
        "/ingest",
        files={"file": ("peblo_pdf_grade1_math_numbers.pdf", b"%PDF-1.4 mock", "application/pdf")},
        data={"subject": "Math", "topic": "Shapes"},
    )
    assert ingest_response.status_code == 200
    source_id = ingest_response.json()["source_id"]

    generated = client.post(
        "/generate-quiz",
        json={
            "source_id": source_id,
            "difficulty": "easy",
            "questions_per_chunk": 3,
            "max_chunks": 1,
            "force_regenerate": True,
        },
    )
    assert generated.status_code == 200
    payload = generated.json()
    assert len(payload) == 3
    assert any(
        item["type"] == "MCQ"
        and "How many sides does a triangle have?" in item["question"]
        and item["answer"] == "3"
        and item["options"] == ["2", "3", "4", "5"]
        for item in payload
    )
    assert any(
        item["type"] == "TRUE_FALSE"
        and item["question"] == "True or False: The number 15 is greater than 12."
        and item["answer"] == "True"
        for item in payload
    )
    assert any(
        item["type"] == "FILL_BLANK"
        and item["question"] == "Fill in the blank: 5 + 5 = ____."
        and item["answer"] == "10"
        for item in payload
    )


def test_generate_quiz_reports_selected_source_filter_conflict() -> None:
    client.post("/seed-samples")
    sources = client.get("/sources").json()
    science_source_id = _find_source_id(sources, "Plants")

    response = client.post(
        "/generate-quiz",
        json={"source_id": science_source_id, "topic": "Shapes", "subject": "Math"},
    )

    assert response.status_code == 404
    assert "Clear the topic/subject filters" in response.json()["detail"]


def test_ingest_infers_grade_when_left_blank(monkeypatch) -> None:
    monkeypatch.setattr(
        ingestion,
        "extract_text_from_pdf",
        lambda _: "A triangle has three sides. A circle is round.",
    )

    response = client.post(
        "/ingest",
        files={"file": ("peblo_pdf_grade1_math_numbers.pdf", b"%PDF-1.4 mock", "application/pdf")},
        data={"subject": "Math", "topic": "Shapes"},
    )

    assert response.status_code == 200
    assert response.json()["grade"] == 1


def test_ingest_rejects_grade_below_one(monkeypatch) -> None:
    monkeypatch.setattr(
        ingestion,
        "extract_text_from_pdf",
        lambda _: "A triangle has three sides. A circle is round.",
    )

    response = client.post(
        "/ingest",
        files={"file": ("peblo_pdf_grade1_math_numbers.pdf", b"%PDF-1.4 mock", "application/pdf")},
        data={"grade": "0", "subject": "Math", "topic": "Shapes"},
    )

    assert response.status_code == 422
