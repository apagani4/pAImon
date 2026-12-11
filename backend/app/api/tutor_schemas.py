"""Contrato HTTP privado explícito, sin pasajes ni contexto interno."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TutorAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question: Annotated[str, Field(min_length=1, max_length=2000)]
    course_code: Literal["IC10"]
    module_code: Literal["0226"]
    ra: Literal["RA1", "RA2", "RA3", "RA4"]
    language: Literal["ca", "es"]
    model: Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")] | None = None

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        if (not value.strip() or any(ord(char) < 32 and char not in "\n\t" for char in value)
                or any(0xD800 <= ord(char) <= 0xDFFF for char in value)):
            raise ValueError("Pregunta incompatible")
        return value.strip()


class TutorCitation(BaseModel):
    citation_id: str
    document_id: str
    document_title: str
    relative_path: str
    learning_outcome_code: str


class TutorAskResponse(BaseModel):
    status: Literal["GENERATED", "GENERATED_WITH_WARNINGS", "NO_CONTEXT", "OLLAMA_ERROR"]
    question: str
    course_code: str
    module_code: str
    ra: str
    language: Literal["ca", "es"]
    model: str
    text: str
    cited_references: list[TutorCitation]
    warnings: list[str]
    error_code: str | None = None
