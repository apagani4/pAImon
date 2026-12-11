"""Cuentas mínimas de alumno. Preparada, NO aplicada por el agente."""
from alembic import op
import sqlalchemy as sa

revision = "20261113_01"
down_revision = "20261112_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("role", sa.String(16), server_default="student", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_accounts")),
        sa.UniqueConstraint("username", name=op.f("uq_user_accounts_username")),
        sa.CheckConstraint("role = 'student'", name=op.f("ck_user_accounts_student_role")),
        sa.CheckConstraint("username ~ '^[a-z0-9_][a-z0-9_-]{2,31}$'",
                           name=op.f("ck_user_accounts_username_format")),
        schema="app",
    )


def downgrade():
    raise RuntimeError("Baja de cuentas requiere revisión y copia de seguridad; no se eliminan datos automáticamente")
