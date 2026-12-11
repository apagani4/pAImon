"""Catálogo inicial v1 aprobado en Bloque C; sin acceso a servicios externos."""

from __future__ import annotations

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Course(Base):
    __tablename__ = "courses"
    __table_args__ = {"schema": "app"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(200))

    # Nunca borrar ni anular FKs desde el ORM al eliminar un curso, incluso
    # si la colección está cargada. PostgreSQL debe aplicar ON DELETE RESTRICT.
    learning_units: Mapped[list[LearningUnit]] = relationship(
        back_populates="course", passive_deletes="all", order_by="LearningUnit.position",
        cascade="save-update, merge",
    )


class LearningUnit(Base):
    __tablename__ = "learning_units"
    __table_args__ = (
        UniqueConstraint("course_id", "position"),
        CheckConstraint("position > 0", name="position_positive"),
        {"schema": "app"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    course_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app.courses.id", ondelete="RESTRICT"),
    )
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))

    course: Mapped[Course] = relationship(
        back_populates="learning_units", cascade="save-update, merge",
    )
