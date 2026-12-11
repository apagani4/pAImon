"""Consultas de solo lectura del catálogo, con parámetros SQLAlchemy."""

from collections.abc import Sequence

from sqlalchemy import RowMapping, select
from sqlalchemy.orm import Session

from app.db.models import Course, LearningUnit


def list_courses(session: Session, *, limit: int, offset: int) -> Sequence[RowMapping]:
    statement = (
        select(Course.id, Course.code, Course.title)
        .order_by(Course.id).limit(limit).offset(offset)
    )
    return session.execute(statement).mappings().all()


def course_exists(session: Session, course_id: int) -> bool:
    return session.scalar(select(Course.id).where(Course.id == course_id)) is not None


def list_learning_units(
    session: Session, course_id: int, *, limit: int, offset: int,
) -> Sequence[RowMapping]:
    statement = (
        select(LearningUnit.id, LearningUnit.course_id, LearningUnit.position, LearningUnit.title)
        .where(LearningUnit.course_id == course_id)
        .order_by(LearningUnit.position, LearningUnit.id).limit(limit).offset(offset)
    )
    return session.execute(statement).mappings().all()
