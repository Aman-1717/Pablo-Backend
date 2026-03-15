import io
import re
import uuid

from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ContentChunk, SourceDocument


def extract_text_from_pdf(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def clean_text(raw_text: str) -> str:
    text = raw_text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def chunk_text(text: str, chunk_size_words: int, chunk_overlap_words: int) -> list[str]:
    words = text.split()
    if not words:
        return []

    step = max(chunk_size_words - chunk_overlap_words, 1)
    chunks: list[str] = []
    for start in range(0, len(words), step):
        chunk_words = words[start : start + chunk_size_words]
        if not chunk_words:
            continue
        chunk = " ".join(chunk_words).strip()
        if chunk:
            chunks.append(chunk)
        if start + chunk_size_words >= len(words):
            break
    return chunks


def infer_metadata(
    filename: str,
    grade: int | None,
    subject: str | None,
    topic: str | None,
) -> tuple[int, str, str]:
    lower_name = filename.lower()
    detected_grade = grade or next(
        (int(match) for match in re.findall(r"grade[_ -]?(\d+)", lower_name)), 1
    )

    detected_subject = subject or "General"
    if subject is None:
        if "math" in lower_name or "number" in lower_name:
            detected_subject = "Math"
        elif "science" in lower_name or "plant" in lower_name:
            detected_subject = "Science"
        elif "english" in lower_name or "grammar" in lower_name:
            detected_subject = "English"

    detected_topic = topic or "General Topic"
    if topic is None:
        if "shape" in lower_name or "number" in lower_name:
            detected_topic = "Numbers, Counting and Shapes"
        elif "plant" in lower_name or "animal" in lower_name:
            detected_topic = "Plants and Animals"
        elif "grammar" in lower_name or "vocabulary" in lower_name:
            detected_topic = "Grammar and Vocabulary"
    return detected_grade, detected_subject, detected_topic


def ingest_text(
    db: Session,
    *,
    filename: str,
    raw_text: str,
    grade: int,
    subject: str,
    topic: str,
    settings: Settings,
) -> SourceDocument:
    cleaned = clean_text(raw_text)
    source_id = f"SRC_{uuid.uuid4().hex[:10].upper()}"
    source = SourceDocument(
        source_id=source_id,
        filename=filename,
        grade=grade,
        subject=subject,
        topic=topic,
        raw_text=raw_text,
        cleaned_text=cleaned,
    )
    db.add(source)
    db.flush()

    for idx, chunk in enumerate(
        chunk_text(cleaned, settings.chunk_size_words, settings.chunk_overlap_words),
        start=1,
    ):
        db.add(
            ContentChunk(
                chunk_id=f"{source_id}_CH_{idx:02d}",
                source_document_id=source.id,
                position=idx,
                text=chunk,
                token_estimate=max(len(chunk.split()), 1),
            )
        )
    db.commit()
    db.refresh(source)
    return source


def ingest_pdf(
    db: Session,
    *,
    filename: str,
    file_bytes: bytes,
    grade: int | None,
    subject: str | None,
    topic: str | None,
    settings: Settings,
) -> SourceDocument:
    extracted = extract_text_from_pdf(file_bytes)
    final_grade, final_subject, final_topic = infer_metadata(filename, grade, subject, topic)
    return ingest_text(
        db,
        filename=filename,
        raw_text=extracted,
        grade=final_grade,
        subject=final_subject,
        topic=final_topic,
        settings=settings,
    )
