"""Validación común del contrato libpq, sin crear engines ni conexiones."""

import os

import psycopg


class DatabaseConfigurationError(RuntimeError):
    """El entorno o el servidor no cumplen el contrato fijo de conexión."""


def validate_connection_environment() -> None:
    # No imprimir valores: PG* puede contener secretos.
    if any(key.startswith("PG") or key == "DATABASE_URL" for key in os.environ):
        raise DatabaseConfigurationError("Configuración externa PostgreSQL no admitida")
    supported = {option.keyword for option in psycopg.pq.Conninfo.get_defaults()}
    if not {b"requirepeer", b"require_auth"} <= supported:
        raise DatabaseConfigurationError("libpq no admite el contrato de autenticación")
