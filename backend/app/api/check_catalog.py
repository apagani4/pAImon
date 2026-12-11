"""Comprobación manual sin escrituras: python -m app.api.check_catalog.

Requiere las dependencias de pruebas existentes (httpx), tablas vacías y ejecución
como paimon-api. No utiliza overrides: ejercita rutas y conexión reales.
"""

import os
import pwd

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.db import session as database
from app.db.catalog import list_learning_units
from app.db.connection_security import DatabaseConfigurationError
from app.main import app


def main() -> int:
    if pwd.getpwuid(os.geteuid()).pw_name != "paimon-api":
        print("ERROR: ejecutar exclusivamente como paimon-api")
        return 1
    try:
        with TestClient(app) as client:
            courses = client.get("/courses")
            if courses.status_code != 200 or courses.json() != []:
                raise RuntimeError("Se esperaba catálogo vacío")
            # Con courses vacío no puede existir un curso con unidades: el
            # contrato HTTP exige 404, no 200 []. No insertar datos para evitarlo.
            units = client.get("/courses/1/learning-units")
            if units.status_code != 404 or units.json() != {"detail": "Curso no encontrado"}:
                raise RuntimeError("Se esperaba curso inexistente")
            # Comprobar también SELECT real en learning_units con el mismo
            # mecanismo de sesiones, sin inventar un curso existente.
            with database.SessionFactory() as session:
                with session.begin():
                    if list_learning_units(session, 1, limit=50, offset=0):
                        raise RuntimeError("Se esperaban unidades vacías")
        print("OK: GET /courses=200 [] | GET /courses/1/learning-units=404 | SELECT learning_units=[]")
        return 0
    except (RuntimeError, SQLAlchemyError, DatabaseConfigurationError):
        print("ERROR: catálogo no verificado; revisar disponibilidad, permisos SELECT y estado vacío")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
