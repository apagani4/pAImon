"""Verificación manual de solo lectura: python -m app.db.check_connection."""

import os
import pwd

from sqlalchemy import text

from app.core.config import DATABASE_IDENTITY
from app.db.session import engine


def main() -> int:
    if pwd.getpwuid(os.geteuid()).pw_name != "paimon-api":
        print("ERROR: ejecutar exclusivamente como usuario Unix paimon-api")
        return 1
    try:
        with engine.connect() as connection:
            row = tuple(connection.execute(text(
                "SELECT current_user, session_user, current_database(), "
                "current_setting('search_path')"
            )).one())
            if row != DATABASE_IDENTITY:
                print("ERROR: contrato de identidad o search_path incompatible")
                return 1
            print("OK: " + " | ".join(row))
            # El context manager revierte la transacción de solo lectura.
        return 0
    except Exception:
        print("ERROR: conexión no verificada; revisar identidad, entorno y socket")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
