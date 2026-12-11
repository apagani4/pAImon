"""Catálogo público inicial: cursos y unidades, sin operaciones de escritura."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from app.api.schemas import CourseResponse, LearningUnitResponse
from app.db import catalog
from app.db.session import DatabaseSession

router = APIRouter()

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=9223372036854775807)]
CourseId = Annotated[int, Path(ge=1, le=9223372036854775807)]


@router.get("/courses", response_model=list[CourseResponse])
def courses(session: DatabaseSession, limit: Limit = 50, offset: Offset = 0) -> list[CourseResponse]:
    return [CourseResponse.model_validate(row)
            for row in catalog.list_courses(session, limit=limit, offset=offset)]


@router.get("/courses/{course_id}/learning-units", response_model=list[LearningUnitResponse])
def learning_units(
    course_id: CourseId, session: DatabaseSession, limit: Limit = 50, offset: Offset = 0,
) -> list[LearningUnitResponse]:
    if not catalog.course_exists(session, course_id):
        raise HTTPException(status_code=404, detail="Curso no encontrado")
    return [LearningUnitResponse.model_validate(row)
            for row in catalog.list_learning_units(session, course_id, limit=limit, offset=offset)]
