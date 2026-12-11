"""Ventanas deterministas por apartado, en caracteres Unicode y sin embeddings."""

from dataclasses import dataclass

from app.content.importer import Document, stable_id


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: str
    course_code: str
    module_code: str
    learning_outcome_code: str | None
    source_repository: str
    relative_path: str
    source_sha256: str
    document_title: str
    heading_path: tuple[str, ...]
    ordinal: int
    start: int
    end: int
    text: str
    requires_teacher_authorized_lab: bool


def chunk_document(document: Document, *, max_chars: int = 1600, overlap: int = 200) -> tuple[Chunk, ...]:
    if max_chars < 1 or overlap < 0 or overlap >= max_chars:
        raise ValueError("Requiere max_chars > overlap >= 0")
    chunks = []
    sections = [(0, ())]
    for heading in document.headings:
        if heading.start == sections[-1][0]:
            sections[-1] = (heading.start, heading.path)
        else:
            sections.append((heading.start, heading.path))
    for i, (section_start, headings) in enumerate(sections):
        section_end = sections[i + 1][0] if i + 1 < len(sections) else len(document.text)
        start = section_start
        while start < section_end:
            end = min(start + max_chars, section_end)
            if end < section_end:
                boundary = document.text.rfind("\n", start + max(overlap + 1, max_chars // 2), end)
                if boundary != -1:
                    end = boundary + 1
            raw = document.text[start:end]
            left = start + len(raw) - len(raw.lstrip())
            right = end - (len(raw) - len(raw.rstrip()))
            if left < right and (not chunks or (chunks[-1].start, chunks[-1].end) != (left, right)):
                text = document.text[left:right]
                chunks.append(Chunk(
                    stable_id(document.id, document.sha256, str(max_chars), str(overlap), str(left), str(right)),
                    document.id, document.course_code, document.module_code, document.learning_outcome_code,
                    document.source_repository, document.relative_path, document.sha256, document.title,
                    headings, len(chunks), left, right, text, document.requires_teacher_authorized_lab,
                ))
            if end == section_end:
                break
            start = max(start + 1, end - overlap)
    return tuple(chunks)
