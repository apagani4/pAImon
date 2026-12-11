"""Configuración Alembic restringida al entorno y metadatos del proyecto."""

import os
from pathlib import Path

import psycopg
from alembic.util import CommandError
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import Base
from app.db import accounts  # Registro de cuentas, sin conexión ni DDL.
from app.db import models  # Registro explícito de las tablas aprobadas en Base.metadata.
from app.db.connection_security import DatabaseConfigurationError
from app.db.migrations import migration_connection

BACKEND = Path(__file__).resolve().parents[2]


def validate_alembic_config(config) -> None:
    # Config personalizada, URL inyectada o conexión prestada: fallo explícito.
    if (not config.config_file_name
            or Path(config.config_file_name).resolve() != BACKEND / "alembic.ini"
            or config.config_ini_section != "alembic"
            or config.attributes):
        raise CommandError("Utilizar exclusivamente backend/alembic.ini sin atributos externos")
    if config.toml_file_name is not None:
        # Alembic 1.20.1 añade este candidato incluso con solo -c alembic.ini.
        # Exigir procedencia CLI, un único INI explícito y ningún TOML efectivo.
        requested = getattr(config.cmd_opts, "config", None)
        if (config.toml_file_name != "pyproject.toml"
                or not isinstance(requested, list) or len(requested) != 1
                or Path(requested[0]).resolve() != BACKEND / "alembic.ini"
                or "ALEMBIC_CONFIG" in os.environ):
            raise CommandError("Configuración TOML externa no admitida")
        try:
            toml_options = config.toml_alembic_config
        except (OSError, ValueError, TypeError, AttributeError, CommandError):
            raise CommandError("No se puede validar el candidato TOML automático") from None
        if toml_options:
            raise CommandError("Opciones [tool.alembic] externas no admitidas")
    section = config.get_section("alembic") or {}
    if set(section) - {"here", "script_location", "prepend_sys_path", "path_separator"}:
        raise CommandError("Opciones Alembic externas no admitidas")
    if Path(config.get_main_option("script_location", "")).resolve() != BACKEND / "alembic":
        raise CommandError("Directorio Alembic incompatible")
    if (Path(config.get_main_option("prepend_sys_path", "")).resolve() != BACKEND
            or config.get_main_option("path_separator") != "os"):
        raise CommandError("Ruta de importación Alembic incompatible")
    options = config.cmd_opts
    if options and (getattr(options, "x", None) or getattr(options, "tag", None)):
        raise CommandError("Argumentos externos Alembic no admitidos")
    for table in Base.metadata.tables.values():
        if table.schema != "app":
            raise CommandError("Todos los modelos deben pertenecer al esquema app")


def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name == "app"
    if type_ == "table":
        return (parent_names.get("schema_name") == "app"
                and f"app.{name}" in Base.metadata.tables)
    return True


def include_object(obj, name, type_, reflected, compare_to):
    # No generar DROP para tablas ajenas o modelos retirados: requieren revisión.
    if reflected and compare_to is None:
        return False
    table = obj if type_ == "table" else getattr(obj, "table", None)
    return table is None or (table.schema == "app" and table.key in Base.metadata.tables)


def run_environment(context) -> None:
    validate_alembic_config(context.config)
    if context.is_offline_mode():
        raise CommandError("Modo offline no admitido: no puede verificar identidad y rol peer")
    try:
        with migration_connection() as connection:
            # El creator ya consolidó y verificó el rol antes de introspección
            # del dialecto, y antes de que configure pueda reflejar metadatos.
            context.configure(
                connection=connection, target_metadata=Base.metadata,
                version_table_schema="app", include_schemas=True,
                include_name=include_name, include_object=include_object,
                compare_type=True, transaction_per_migration=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    except (DatabaseConfigurationError, SQLAlchemyError, psycopg.Error):
        raise CommandError("Migraciones detenidas: conexión o contrato de identidad incompatible") from None
