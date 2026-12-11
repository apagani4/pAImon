"""Cuenta mínima de alumno; no contiene conversaciones ni datos de otros módulos."""
import uuid

from sqlalchemy import CheckConstraint, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (
        CheckConstraint("role = 'student'", name="student_role"),
        CheckConstraint("username ~ '^[a-z0-9_][a-z0-9_-]{2,31}$'", name="username_format"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(16), default="student", server_default="student")
