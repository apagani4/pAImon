"""Contrato de persistencia, sin servidor PostgreSQL ni DDL."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import DATABASE_CONNECT_ARGS, DATABASE_IDENTITY
from app.db import session as db


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for key in os.environ:
        if key.startswith("PG") or key == "DATABASE_URL":
            monkeypatch.delenv(key)


def test_effective_driver_parameters(monkeypatch):
    captured = {}

    def connect(*args, **kwargs):
        captured.update(kwargs)
        raise psycopg.OperationalError("synthetic unavailable")

    monkeypatch.setattr(db.engine.dialect, "connect", connect)
    with pytest.raises(OperationalError):
        with db.engine.connect():
            pytest.fail("No debe conectar")
    assert db.engine.dialect.name == "postgresql"
    assert db.engine.dialect.driver == "psycopg"
    assert isinstance(captured.pop("context"), psycopg.adapt.AdaptersMap)
    assert captured == DATABASE_CONNECT_ARGS
    assert captured["host"] == "/run/postgresql"
    assert captured["port"] == 5432
    assert captured["user"] == "paimon_api_login"
    assert captured["dbname"] == "paimon"
    assert captured["requirepeer"] == "postgres"
    assert captured["require_auth"] == "none"
    assert captured["connect_timeout"] == 5
    assert not {"password", "hostaddr", "service", "options"} & captured.keys()
    # El prefijo es un dispositivo, no puede contener un archivo de contraseñas.
    with pytest.raises(NotADirectoryError):
        open(captured["passfile"])


@pytest.mark.parametrize("key", ["PGHOST", "PGHOSTADDR", "PGPASSWORD", "PGPASSFILE", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "PGREQUIREAUTH", "DATABASE_URL"])
def test_external_configuration_rejected(monkeypatch, key):
    monkeypatch.setenv(key, "synthetic")
    with pytest.raises(db.DatabaseConfigurationError):
        db.enforce_connection_contract(None, None, [], DATABASE_CONNECT_ARGS.copy())


def test_missing_libpq_support(monkeypatch):
    monkeypatch.setattr(psycopg.pq.Conninfo, "get_defaults", lambda: [])
    with pytest.raises(db.DatabaseConfigurationError):
        db.validate_connection_environment()


@pytest.mark.parametrize("params", [{"host": "localhost"}, {"user": "paimon_migrate_login"}, {"password": "synthetic"}])
def test_modified_contract_rejected(params):
    with pytest.raises(db.DatabaseConfigurationError):
        db.enforce_connection_contract(None, None, [], DATABASE_CONNECT_ARGS | params)


def test_real_session_creation_without_connection():
    with db.SessionFactory() as session:
        assert isinstance(session, Session)
        assert session.bind is db.engine
        assert not session.in_transaction()


@pytest.fixture
def managed_session(monkeypatch):
    session = MagicMock(spec=Session)
    session.__enter__.return_value = session
    monkeypatch.setattr(db, "SessionFactory", lambda: session)
    return session


def test_session_success_closes_and_commits(managed_session):
    dependency = db.get_session()
    assert next(dependency) is managed_session
    with pytest.raises(StopIteration):
        next(dependency)
    managed_session.begin.return_value.__exit__.assert_called_once_with(None, None, None)
    managed_session.__exit__.assert_called_once_with(None, None, None)


@pytest.mark.parametrize("error", [ValueError("synthetic"), OperationalError("hidden", {}, Exception("internal"))])
def test_session_failure_rolls_back_and_closes(managed_session, error):
    dependency = db.get_session()
    next(dependency)
    with pytest.raises(HTTPException if isinstance(error, OperationalError) else ValueError):
        dependency.throw(error)
    assert managed_session.begin.return_value.__exit__.call_args.args[0] is type(error)
    managed_session.__exit__.assert_called_once()


def test_connection_failure_is_controlled_and_session_closed(managed_session):
    app = FastAPI()

    @app.get("/synthetic")
    def synthetic(session: db.DatabaseSession):
        session.execute("synthetic")
        return {"ok": True}

    managed_session.execute.side_effect = OperationalError("hidden", {}, Exception("internal"))
    with TestClient(app) as client:
        response = client.get("/synthetic")
    assert response.status_code == 503
    assert response.json() == {"detail": "Base de datos no disponible"}
    managed_session.__exit__.assert_called_once()


def test_commit_failure_happens_before_response(managed_session):
    app = FastAPI()

    @app.get("/synthetic")
    def synthetic(session: db.DatabaseSession):
        return {"ok": True}

    managed_session.begin.return_value.__exit__.side_effect = OperationalError("hidden", {}, Exception("internal"))
    with TestClient(app) as client:
        assert client.get("/synthetic").status_code == 503
    managed_session.__exit__.assert_called_once()


@pytest.mark.parametrize("identity", [DATABASE_IDENTITY, ("wrong",) * 4])
def test_server_identity_and_search_path(identity):
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value.fetchone.return_value = identity
    if identity == DATABASE_IDENTITY:
        db.verify_server_identity(connection, None)
    else:
        with pytest.raises(db.DatabaseConfigurationError):
            db.verify_server_identity(connection, None)
    connection.rollback.assert_called_once()
    if identity != DATABASE_IDENTITY:
        connection.close.assert_called_once()
    else:
        connection.close.assert_not_called()
    query = connection.cursor.return_value.__enter__.return_value.execute.call_args.args[0]
    assert query.startswith("SELECT ")


def test_import_and_lifespan_without_connections_or_tables():
    result = subprocess.run([sys.executable, "-c", '''
from unittest.mock import patch
from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from fastapi.testclient import TestClient
with patch.object(Engine, "connect", side_effect=AssertionError("connection")), patch.object(MetaData, "create_all", side_effect=AssertionError("DDL")):
    from app.main import app
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
'''], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_shutdown_disposes_pool(monkeypatch):
    from app.main import app
    dispose = MagicMock()
    monkeypatch.setattr(db.engine, "dispose", dispose)
    with TestClient(app):
        dispose.assert_not_called()
    dispose.assert_called_once()


@pytest.mark.parametrize("fail", [False, True])
def test_real_session_transaction_lifecycle(monkeypatch, fail):
    from sqlalchemy import event

    events = []

    class TrackedSession(Session):
        def close(self):
            events.append("close")
            super().close()

    session = TrackedSession()
    event.listen(session, "after_commit", lambda session: events.append("commit"))
    event.listen(session, "after_rollback", lambda session: events.append("rollback"))
    monkeypatch.setattr(db, "SessionFactory", lambda: session)
    dependency = db.get_session()
    assert next(dependency) is session
    if fail:
        with pytest.raises(ValueError):
            dependency.throw(ValueError("synthetic"))
        assert events == ["rollback", "close"]
    else:
        with pytest.raises(StopIteration):
            next(dependency)
        assert events == ["commit", "close"]
    assert not session.in_transaction()
