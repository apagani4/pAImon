"""Catálogo inicial v1: courses y learning_units, aprobado en Bloque C.

Revision ID: 20261112_01
Revises: None
"""

from alembic import op
import sqlalchemy as sa

revision = "20261112_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "courses",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_courses")),
        sa.UniqueConstraint("code", name=op.f("uq_courses_code")),
        schema="app",
    )
    op.create_table(
        "learning_units",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("course_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_units")),
        sa.ForeignKeyConstraint(
            ["course_id"], ["app.courses.id"], ondelete="RESTRICT",
            name=op.f("fk_learning_units_course_id_courses"),
        ),
        sa.UniqueConstraint("course_id", "position", name=op.f("uq_learning_units_course_id")),
        sa.CheckConstraint("position > 0", name=op.f("ck_learning_units_position_positive")),
        schema="app",
    )


def downgrade() -> None:
    op.drop_table("learning_units", schema="app")
    op.drop_table("courses", schema="app")
