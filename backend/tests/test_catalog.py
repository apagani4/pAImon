"""Rutas reales y consultas SELECT con sesiones dobles, sin PostgreSQL ni DDL."""

import operator
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.api.schemas import CourseResponse, LearningUnitResponse
from app.db import session as database
from app.main import app


class MemoryResult:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


class CatalogSession(Session):
    """Transacciones Session reales; evalúa solo el SELECT simple contra datos RAM.

    Se respetan filtros, orden y paginación presentes en la sentencia del producto;
    no devuelve resultados preordenados que oculten un ORDER BY ausente.
    """

    def __init__(self, data, fail_at=None, fail_commit=False):
        super().__init__()
        self.data = data
        self.fail_at = fail_at
        self.statements = []
        self.events = []
        event.listen(self, "after_commit", lambda session: self.events.append("commit"))
        event.listen(self, "after_rollback", lambda session: self.events.append("rollback"))
        if fail_commit:
            event.listen(self, "before_commit", self.reject_commit)

    def reject_commit(self, session):
        raise OperationalError("internal socket", {}, Exception("synthetic private failure"))

    def execute(self, statement, *args, **kwargs):
        assert isinstance(statement, Select), "Solo SELECT; nunca INSERT/UPDATE/DELETE/DDL"
        self.statements.append(statement)
        if self.fail_at == len(self.statements):
            raise OperationalError("internal socket", {}, Exception("synthetic private failure"))
        columns = list(statement.selected_columns)
        tables = {column.table.name for column in columns}
        assert len(tables) == 1
        rows = list(self.data[tables.pop()])
        for clause in statement._where_criteria:
            assert clause.operator is operator.eq
            rows = [row for row in rows if row[clause.left.key] == clause.right.value]
        ordering = tuple(column.key for column in statement._order_by_clauses)
        if ordering:
            rows.sort(key=lambda row: tuple(row[key] for key in ordering))
        offset = statement._offset_clause.value if statement._offset_clause is not None else 0
        limit = statement._limit_clause.value if statement._limit_clause is not None else None
        rows = rows[offset:] if limit is None else rows[offset:offset + limit]
        return MemoryResult([{column.key: row[column.key] for column in columns} for row in rows])

    def scalar(self, statement, *args, **kwargs):
        rows = self.execute(statement).all()
        return next(iter(rows[0].values())) if rows else None

    def close(self):
        self.events.append("close")
        super().close()


@pytest.fixture
def catalog_client(monkeypatch):
    state = {"courses": [], "learning_units": [], "sessions": [], "fail_at": None, "fail_commit": False}

    def factory():
        session = CatalogSession(state, state["fail_at"], state["fail_commit"])
        state["sessions"].append(session)
        return session

    monkeypatch.setattr(database, "SessionFactory", factory)
    with TestClient(app) as client:
        yield client, state
    for session in state["sessions"]:
        assert session.events[-1] == "close"
        assert not session.in_transaction()


def seed(state):
    # Datos sintéticos de prueba en memoria; no se insertan en ninguna base.
    state["courses"] = [
        {"id": 3, "code": "SYN-C", "title": "Synthetic C"},
        {"id": 1, "code": "SYN-A", "title": "Synthetic A"},
        {"id": 2, "code": "SYN-B", "title": "Synthetic B"},
    ]
    state["learning_units"] = [
        {"id": 30, "course_id": 1, "position": 3, "title": "Synthetic third"},
        {"id": 20, "course_id": 2, "position": 1, "title": "Other course"},
        {"id": 10, "course_id": 1, "position": 1, "title": "Synthetic first"},
        {"id": 15, "course_id": 1, "position": 2, "title": "Synthetic second"},
    ]


def test_empty_courses_and_default_pagination(catalog_client):
    client, state = catalog_client
    response = client.get("/courses")
    assert response.status_code == 200
    assert response.json() == []
    session, = state["sessions"]
    statement, = session.statements
    assert statement._limit_clause.value == 50
    assert statement._offset_clause.value == 0
    assert session.events == ["commit", "close"]


def test_multiple_courses_stable_order_and_public_contract(catalog_client):
    client, state = catalog_client
    seed(state)
    state["courses"][0]["private"] = "must not serialize"
    response = client.get("/courses")
    assert response.status_code == 200
    assert response.json() == sorted(
        [{key: row[key] for key in ("id", "code", "title")} for row in state["courses"]],
        key=lambda row: row["id"],
    )


@pytest.mark.parametrize("query,expected", [
    ("limit=1&offset=1", [2]), ("limit=100&offset=0", [1, 2, 3]),
    ("limit=2&offset=2", [3]), ("offset=20", []),
])
def test_courses_pagination(catalog_client, query, expected):
    client, state = catalog_client
    seed(state)
    response = client.get("/courses?" + query)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == expected


@pytest.mark.parametrize("path", ["/courses", "/courses/1/learning-units"])
@pytest.mark.parametrize("query", [
    "limit=0", "limit=-1", "limit=101", "limit=text", "limit=1.5",
    "offset=-1", "offset=text", "offset=1.5", "offset=9223372036854775808",
])
def test_pagination_validation(catalog_client, path, query):
    client, state = catalog_client
    assert client.get(path + "?" + query).status_code == 422
    assert all(not session.statements for session in state["sessions"])


@pytest.mark.parametrize("identifier", ["0", "-1", "abc", "1.5", "9223372036854775808"])
def test_course_id_validation(catalog_client, identifier):
    client, state = catalog_client
    assert client.get(f"/courses/{identifier}/learning-units").status_code == 422
    assert all(not session.statements for session in state["sessions"])


def test_missing_course_404_without_unit_query(catalog_client):
    client, state = catalog_client
    response = client.get("/courses/1/learning-units")
    assert response.status_code == 404
    assert response.json() == {"detail": "Curso no encontrado"}
    session, = state["sessions"]
    assert len(session.statements) == 1
    assert session.events == ["rollback", "close"]


def test_existing_course_without_units(catalog_client):
    client, state = catalog_client
    seed(state)
    response = client.get("/courses/3/learning-units")
    assert response.status_code == 200
    assert response.json() == []


def test_units_order_isolation_and_exact_contract(catalog_client):
    client, state = catalog_client
    seed(state)
    response = client.get("/courses/1/learning-units")
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [10, 15, 30]
    assert all(set(row) == {"id", "course_id", "position", "title"} for row in response.json())
    assert all(row["course_id"] == 1 for row in response.json())
    assert [row["id"] for row in client.get("/courses/2/learning-units").json()] == [20]
    statement = state["sessions"][0].statements[1]
    assert [column.key for column in statement._order_by_clauses] == ["position", "id"]


@pytest.mark.parametrize("query,expected", [("limit=1&offset=1", [15]), ("offset=99", [])])
def test_units_pagination(catalog_client, query, expected):
    client, state = catalog_client
    seed(state)
    response = client.get("/courses/1/learning-units?" + query)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == expected


@pytest.mark.parametrize("path,fail_at", [
    ("/courses", 1), ("/courses/1/learning-units", 1), ("/courses/1/learning-units", 2),
])
def test_database_errors_are_controlled_and_sessions_close(catalog_client, path, fail_at):
    client, state = catalog_client
    seed(state)
    state["fail_at"] = fail_at
    response = client.get(path)
    assert response.status_code == 503
    assert response.json() == {"detail": "Base de datos no disponible"}
    session, = state["sessions"]
    assert session.events == ["rollback", "close"]
    assert not session.in_transaction()


def test_finalization_failure_does_not_send_success(catalog_client):
    client, state = catalog_client
    state["fail_commit"] = True
    response = client.get("/courses")
    assert response.status_code == 503
    assert state["sessions"][0].events == ["rollback", "close"]


def test_queries_are_select_only_parameterized_and_schema_qualified(catalog_client):
    client, state = catalog_client
    seed(state)
    client.get("/courses?limit=7&offset=2")
    client.get("/courses/1/learning-units?limit=3&offset=1")
    statements = [statement for session in state["sessions"] for statement in session.statements]
    assert len(statements) == 3
    for statement in statements:
        assert isinstance(statement, Select)
        sql = statement.compile(dialect=postgresql.dialect())
        assert str(sql).startswith("SELECT ")
        assert "app." in str(sql)
        assert not {"INSERT", "UPDATE", "DELETE"} & set(str(sql).split())
    assert statements[0].compile(dialect=postgresql.dialect()).params == {"param_1": 7, "param_2": 2}
    unit_sql = statements[2].compile(dialect=postgresql.dialect())
    assert "WHERE app.learning_units.course_id = %(course_id_1)s" in str(unit_sql)
    assert unit_sql.params["course_id_1"] == 1


def test_response_models_validate_required_fields():
    with pytest.raises(ValidationError):
        CourseResponse.model_validate({"id": "invalid", "code": "SYN", "title": "Synthetic"})
    with pytest.raises(ValidationError):
        LearningUnitResponse.model_validate({"id": 1, "course_id": 1, "position": 1})


def test_health_does_not_use_session(catalog_client):
    client, state = catalog_client
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert not state["sessions"]


def test_catalog_routes_are_unique_and_schemas_explicit(catalog_client):
    client, _ = catalog_client
    schema = client.get("/openapi.json").json()
    assert "/courses" in schema["paths"]
    assert "/courses/{course_id}/learning-units" in schema["paths"]
    assert set(schema["paths"]["/courses"]) == {"get"}
    assert set(schema["paths"]["/courses/{course_id}/learning-units"]) == {"get"}
    for name, fields in [("CourseResponse", {"id", "code", "title"}),
                         ("LearningUnitResponse", {"id", "course_id", "position", "title"})]:
        assert set(schema["components"]["schemas"][name]["properties"]) == fields


def test_import_and_startup_without_database_or_ddl():
    script = '''
from unittest.mock import patch
import psycopg
from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from fastapi.testclient import TestClient
with patch.object(psycopg, "connect", side_effect=AssertionError("DB")), patch.object(Engine, "connect", side_effect=AssertionError("SQL")), patch.object(MetaData, "create_all", side_effect=AssertionError("DDL")):
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/openapi.json").status_code == 200
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_manual_checker_empty_catalog_without_inserts(catalog_client, monkeypatch, capsys):
    from types import SimpleNamespace
    from app.api import check_catalog

    client, state = catalog_client
    monkeypatch.setattr(check_catalog.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="paimon-api"))
    assert check_catalog.main() == 0
    assert "GET /courses/1/learning-units=404" in capsys.readouterr().out
    assert len(state["sessions"]) == 3
    assert all(isinstance(statement, Select) for session in state["sessions"] for statement in session.statements)


def test_manual_checker_rejects_wrong_identity(monkeypatch, capsys):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.api import check_catalog

    monkeypatch.setattr(check_catalog.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="other"))
    client = MagicMock(side_effect=AssertionError("No debe iniciar peticiones"))
    monkeypatch.setattr(check_catalog, "TestClient", client)
    assert check_catalog.main() == 1
    client.assert_not_called()
    assert "paimon-api" in capsys.readouterr().out


def test_manual_checker_nonempty_catalog_stops_without_data_output(catalog_client, monkeypatch, capsys):
    from types import SimpleNamespace
    from app.api import check_catalog

    client, state = catalog_client
    seed(state)
    monkeypatch.setattr(check_catalog.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="paimon-api"))
    assert check_catalog.main() == 1
    assert "SYN" not in capsys.readouterr().out
