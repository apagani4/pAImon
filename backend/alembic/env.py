"""Entrada Alembic; no se utiliza desde el arranque FastAPI."""

from alembic import context

from app.db.alembic_environment import run_environment

run_environment(context)
