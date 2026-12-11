"""Contratos públicos explícitos del catálogo; sin relaciones ORM."""

from pydantic import BaseModel


class CourseResponse(BaseModel):
    id: int
    code: str
    title: str


class LearningUnitResponse(BaseModel):
    id: int
    course_id: int
    position: int
    title: str
