"""Comprobación manual sin DDL: python -m app.db.check_migrations."""

import psycopg
from sqlalchemy.exc import SQLAlchemyError

from app.db.connection_security import DatabaseConfigurationError
from app.db.migrations import (
    CREATE_PRIVILEGE_SQL, EFFECTIVE_IDENTITY, IDENTITY_SQL, migration_connection,
)


def main() -> int:
    try:
        # El mismo creator que Alembic verifica login, SET ROLE, commit y rollback.
        with migration_connection() as connection:
            identity = tuple(connection.exec_driver_sql(IDENTITY_SQL).one())
            if identity != EFFECTIVE_IDENTITY:
                raise DatabaseConfigurationError("Identidad efectiva incompatible")
            if connection.exec_driver_sql(CREATE_PRIVILEGE_SQL).scalar_one() is not True:
                raise DatabaseConfigurationError("Falta CREATE sobre app")
            connection.rollback()
            with connection.begin():
                after_rollback = tuple(connection.exec_driver_sql(IDENTITY_SQL).one())
                if after_rollback != EFFECTIVE_IDENTITY:
                    raise DatabaseConfigurationError("Rol perdido tras rollback")
            print("OK: " + " | ".join(identity) + " | CREATE app=true | rol tras rollback=OK")
        return 0
    except (DatabaseConfigurationError, SQLAlchemyError, psycopg.Error):
        print("ERROR: migrador no verificado; revisar identidad Unix, entorno y contrato peer")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
