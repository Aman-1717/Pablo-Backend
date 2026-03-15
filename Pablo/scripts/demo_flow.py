import argparse
import json
import mimetypes
import uuid
from pathlib import Path
from urllib import error, parse, request


def post_json(base_url: str, endpoint: str, payload: dict) -> dict:
    req = request.Request(
        f"{base_url}{endpoint}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return read_json(req)


def post_empty(base_url: str, endpoint: str) -> dict:
    req = request.Request(f"{base_url}{endpoint}", data=b"", method="POST")
    return read_json(req)


def get_json(base_url: str, endpoint: str, query: dict | None = None) -> dict | list:
    url = f"{base_url}{endpoint}"
    if query:
        url = f"{url}?{parse.urlencode({k: v for k, v in query.items() if v is not None and v != ''})}"
    return read_json(request.Request(url, method="GET"))


def read_json(req: request.Request) -> dict | list:
    try:
        with request.urlopen(req) as response:
            return json.loads(response.read().decode())
    except error.HTTPError as exc:
        body = exc.read().decode(errors="ignore")
        raise SystemExit(f"HTTP {exc.code} for {req.full_url}: {body}") from exc


def encode_multipart(fields: dict[str, str], file_path: Path) -> tuple[bytes, str]:
    boundary = f"----PebloBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(file_path.name)[0] or "application/pdf"
    lines: list[bytes] = []
    for key, value in fields.items():
        lines.extend(
            [
                f"--{boundary}".encode(),
                f'Content-Disposition: form-data; name="{key}"'.encode(),
                b"",
                str(value).encode(),
            ]
        )
    lines.extend(
        [
            f"--{boundary}".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"'.encode(),
            f"Content-Type: {mime}".encode(),
            b"",
            file_path.read_bytes(),
        ]
    )
    lines.append(f"--{boundary}--".encode())
    body = b"\r\n".join(lines) + b"\r\n"
    return body, boundary


def post_pdf(base_url: str, file_path: Path, grade: int | None, subject: str | None, topic: str | None) -> dict:
    fields = {k: str(v) for k, v in {"grade": grade, "subject": subject, "topic": topic}.items() if v is not None}
    body, boundary = encode_multipart(fields, file_path)
    req = request.Request(
        f"{base_url}/ingest",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    return read_json(req)


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo the Peblo quiz engine API flow.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--student-id", default="S001")
    parser.add_argument("--topic", default="Shapes")
    parser.add_argument("--difficulty", default="easy", choices=["easy", "medium", "hard"])
    parser.add_argument("--questions-per-chunk", type=int, default=3)
    parser.add_argument("--pdf", type=Path, help="Optional PDF path to ingest instead of seeding samples.")
    parser.add_argument("--grade", type=int)
    parser.add_argument("--subject")
    parser.add_argument("--topic-meta", help="Optional topic metadata for PDF ingestion.")
    args = parser.parse_args()

    print("\n== Health ==")
    print(json.dumps(get_json(args.base_url, "/health"), indent=2))

    print("\n== Ingestion ==")
    if args.pdf:
        ingest_result = post_pdf(args.base_url, args.pdf, args.grade, args.subject, args.topic_meta)
    else:
        ingest_result = post_empty(args.base_url, "/seed-samples")
    print(json.dumps(ingest_result, indent=2))

    print("\n== Generate quiz ==")
    generated = post_json(
        args.base_url,
        "/generate-quiz",
        {
            "topic": args.topic,
            "difficulty": args.difficulty,
            "questions_per_chunk": args.questions_per_chunk,
        },
    )
    print(json.dumps(generated, indent=2))

    print("\n== Fetch quiz ==")
    quiz = get_json(
        args.base_url,
        "/quiz",
        {"topic": args.topic, "student_id": args.student_id, "limit": 3},
    )
    print(json.dumps(quiz, indent=2))
    if not quiz:
        raise SystemExit("No quiz questions returned.")

    answer_map = {item["question_id"]: item["answer"] for item in generated if "answer" in item}
    selected = quiz[0]
    selected_answer = answer_map.get(selected["question_id"], "True")

    print("\n== Submit answer ==")
    submission = post_json(
        args.base_url,
        "/submit-answer",
        {
            "student_id": args.student_id,
            "question_id": selected["question_id"],
            "selected_answer": selected_answer,
        },
    )
    print(json.dumps(submission, indent=2))

    print("\n== Student profile ==")
    profile = get_json(args.base_url, f"/students/{args.student_id}")
    print(json.dumps(profile, indent=2))


if __name__ == "__main__":
    main()