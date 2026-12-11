"""Conexiones exclusivas de Alembic, sin importar el engine web."""

import os
import pwd
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.pool import NullPool

from app.db.connection_security import (
    DatabaseConfigurationError, validate_connection_environment,
)

MIGRATION_CONNECT_ARGS = {
    "host": "/run/postgresql",
    "port": 5432,
    "dbname": "paimon",
    "user": "paimon_migrate_login",
    "requirepeer": "postgres",
    "require_auth": "none",
    "connect_timeout": 5,
    "passfile": "/dev/null/paimon-no-password",
}
IDENTITY_SQL = (
    "SELECT current_user, session_user, current_database(), "
    "current_setting('search_path')"
)
INITIAL_IDENTITY = (
    "paimon_migrate_login", "paimon_migrate_login", "paimon", "pg_catalog, app, pg_temp"
)
EFFECTIVE_IDENTITY = (
    "paimon_migrator", "paimon_migrate_login", "paimon", "pg_catalog, app, pg_temp"
)
CREATE_PRIVILEGE_SQL = (
    "SELECT pg_catalog.has_schema_privilege(current_user, 'app', 'CREATE')"
)


def require_migration_user() -> None:
    if pwd.getpwuid(os.geteuid()).pw_name != "paimon-migrate":
        raise DatabaseConfigurationError("Ejecutar exclusivamente como paimon-migrate")


def verify_identity(
    connection: psycopg.Connection, expected: tuple[str, ...] = EFFECTIVE_IDENTITY,
) -> None:
    """SELECT DBAPI: también funciona como guardia sin recursión de eventos."""
    with connection.cursor() as cursor:
        cursor.execute(IDENTITY_SQL)
        if tuple(cursor.fetchone()) != expected:
            raise DatabaseConfigurationError("Identidad o search_path de migración incompatible")


def initialize_role(connection: psycopg.Connection) -> None:
    """Consolidar SET ROLE antes de toda introspección de SQLAlchemy/Alembic.

    Los SELECT posteriores abren otra transacción que se revierte deliberadamente.
    La última verificación comprueba el rol tras ese rollback; también se limpia.
    No se confirma ninguna operación de migración en esta inicialización.
    """
    verify_identity(connection, INITIAL_IDENTITY)
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION ROLE paimon_migrator")
    verify_identity(connection)
    connection.commit()
    verify_identity(connection)
    connection.rollback()
    verify_identity(connection)
    connection.rollback()


def _connect_migrator() -> psycopg.Connection:
    require_migration_user()
    validate_connection_environment()
    connection = psycopg.connect(**MIGRATION_CONNECT_ARGS)
    try:
        initialize_role(connection)
        return connection
    except BaseException:
        connection.close()
        raise


def guard_migration_statement(connection, cursor, statement, parameters, context, executemany):
    # Verificar antes de cada sentencia, incluso después de rollback, commit,
    # autocommit o reconexión. No sustituir un rol perdido ni reintentar trabajo.
    try:
        verify_identity(connection.connection.driver_connection)
    except BaseException:
        connection.invalidate()
        raise


def create_migration_engine() -> Engine:
    engine = create_engine(
        "postgresql+psycopg://", creator=_connect_migrator,
        poolclass=NullPool, hide_parameters=True,
    )
    event.listen(engine, "before_cursor_execute", guard_migration_statement)
    return engine


@contextmanager
def migration_connection() -> Iterator[Connection]:
    engine = create_migration_engine()
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()
