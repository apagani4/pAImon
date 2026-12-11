"""Engine por proceso y unidades de trabajo síncronas para FastAPI."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import (
    DATABASE_CONNECT_ARGS, DATABASE_DRIVER, DATABASE_IDENTITY,
)

from app.db.connection_security import (
    DatabaseConfigurationError, validate_connection_environment,
)

engine = create_engine(
    f"{DATABASE_DRIVER}://",
    connect_args=DATABASE_CONNECT_ARGS.copy(),
    pool_size=2,
    max_overflow=0,
    pool_timeout=5,
    pool_pre_ping=True,
    hide_parameters=True,
)
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)


@event.listens_for(engine, "do_connect")
def enforce_connection_contract(dialect, connection_record, cargs, cparams):
    validate_connection_environment()
    # No aceptar ampliaciones que puedan activar servicios, TCP o contraseñas.
    parameters = {key: value for key, value in cparams.items() if key != "context"}
    if cargs not in ([], [""]) or parameters != DATABASE_CONNECT_ARGS:
        raise DatabaseConfigurationError("Parámetros de conexión incompatibles")


@event.listens_for(engine, "connect")
def verify_server_identity(connection, connection_record):
    try:
        _verify_server_identity(connection)
    except BaseException:
        connection.close()
        raise


def _verify_server_identity(connection) -> None:
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_user, session_user, current_database(), "
                "current_setting('search_path')"
            )
            if tuple(cursor.fetchone()) != DATABASE_IDENTITY:
                raise DatabaseConfigurationError("Identidad o search_path incompatibles")
    finally:
        # No dejar la comprobación dentro de la transacción de la petición.
        connection.rollback()


def get_session() -> Iterator[Session]:
    """Commit al terminar; rollback ante errores y cierre en todos los caminos.

    Usar en endpoints def. DatabaseSession termina la unidad de trabajo antes
    de enviar la respuesta. No mantenerla abierta durante llamadas de inferencia.
    """
    try:
        with SessionFactory() as session:
            with session.begin():
                yield session
    except (OperationalError, InterfaceError, TimeoutError, DatabaseConfigurationError):
        raise HTTPException(status_code=503, detail="Base de datos no disponible") from None


DatabaseSession = Annotated[Session, Depends(get_session, scope="function")]
