"""Migraciones sin PostgreSQL: dobles transaccionales, no evidencia operativa."""

import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import psycopg
import pytest
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import Column, Integer, MetaData, Table, event
from sqlalchemy.pool import NullPool

from app.db import alembic_environment as env
from app.db import migrations as migration
from app.db.base import Base
from app.db.connection_security import DatabaseConfigurationError


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for key in os.environ:
        if key.startswith("PG") or key == "DATABASE_URL":
            monkeypatch.delenv(key)
    monkeypatch.setattr(migration, "require_migration_user", lambda: None)


class TransactionalConnection:
    """Doble que deshace SET SESSION ROLE si falta el commit de inicialización."""

    def __init__(self):
        self.role = self.saved_role = "paimon_migrate_login"
        self.login = "paimon_migrate_login"
        self.database = "paimon"
        self.path = "pg_catalog, app, pg_temp"
        self.events = []
        self.last_sql = None
        self.fail_set = False
        self.fail_commit = False
        self.lose_role_on_rollback = False
        self.closed = False

    @contextmanager
    def cursor(self):
        yield self

    def execute(self, sql):
        self.events.append(sql)
        self.last_sql = sql
        if sql == "SET SESSION ROLE paimon_migrator":
            if self.fail_set:
                raise psycopg.OperationalError("synthetic SET denied")
            self.role = "paimon_migrator"
        else:
            assert sql == migration.IDENTITY_SQL, "Sin DDL ni otra consulta en inicialización"

    def fetchone(self):
        return self.role, self.login, self.database, self.path

    def commit(self):
        self.events.append("COMMIT")
        if self.fail_commit:
            raise psycopg.OperationalError("synthetic commit failed")
        self.saved_role = self.role

    def rollback(self):
        self.events.append("ROLLBACK")
        self.role = self.saved_role
        if self.lose_role_on_rollback:
            self.role = "paimon_migrate_login"

    def close(self):
        self.events.append("CLOSE")
        self.closed = True


@pytest.fixture
def dbapi(monkeypatch):
    connection = TransactionalConnection()
    connect = MagicMock(return_value=connection)
    monkeypatch.setattr(migration.psycopg, "connect", connect)
    return connection, connect


def test_engine_contract_and_separation():
    from app.db.session import engine as api_engine

    engine = migration.create_migration_engine()
    try:
        assert engine is not api_engine
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
        assert event.contains(engine, "before_cursor_execute", migration.guard_migration_statement)
        assert isinstance(engine.pool, NullPool)
        assert not isinstance(api_engine.pool, NullPool)
        assert not engine.url.host and not engine.url.password
        assert Base.metadata.schema == "app"
        assert set(Base.metadata.tables) == {"app.courses", "app.learning_units", "app.user_accounts"}
    finally:
        engine.dispose()


def test_effective_driver_contract_and_transaction_order(dbapi):
    connection, connect = dbapi
    assert migration._connect_migrator() is connection
    connect.assert_called_once_with(**migration.MIGRATION_CONNECT_ARGS)
    params = connect.call_args.kwargs
    assert params == {
        "host": "/run/postgresql", "port": 5432, "dbname": "paimon",
        "user": "paimon_migrate_login", "requirepeer": "postgres",
        "require_auth": "none", "connect_timeout": 5,
        "passfile": "/dev/null/paimon-no-password",
    }
    assert not {"password", "hostaddr", "service", "options"} & params.keys()
    assert connection.events == [
        migration.IDENTITY_SQL, "SET SESSION ROLE paimon_migrator",
        migration.IDENTITY_SQL, "COMMIT", migration.IDENTITY_SQL, "ROLLBACK",
        migration.IDENTITY_SQL, "ROLLBACK",
    ]
    assert connection.role == connection.saved_role == "paimon_migrator"
    assert not connection.closed


def test_fake_detects_missing_commit():
    connection = TransactionalConnection()
    connection.execute("SET SESSION ROLE paimon_migrator")
    connection.rollback()
    assert connection.role == "paimon_migrate_login"
    # Este doble prueba la lógica del cliente, no semántica de PostgreSQL real.


@pytest.mark.parametrize("attribute,value", [
    ("login", "paimon_api_login"), ("role", "paimon_migrator"),
    ("database", "other"), ("path", "public"),
    ("fail_set", True), ("fail_commit", True), ("lose_role_on_rollback", True),
])
def test_initialization_failure_closes_connection(dbapi, attribute, value):
    connection, connect = dbapi
    setattr(connection, attribute, value)
    with pytest.raises((DatabaseConfigurationError, psycopg.OperationalError)):
        migration._connect_migrator()
    assert connection.closed
    if attribute in {"login", "role", "database", "path"}:
        assert "SET SESSION ROLE paimon_migrator" not in connection.events
        assert "COMMIT" not in connection.events


@pytest.mark.parametrize("key", ["PGHOST", "PGHOSTADDR", "PGUSER", "PGPASSWORD", "PGPASSFILE", "PGSERVICE", "PGOPTIONS", "DATABASE_URL"])
def test_external_environment_rejected_before_connect(monkeypatch, dbapi, key):
    monkeypatch.setenv(key, "synthetic")
    with pytest.raises(DatabaseConfigurationError):
        migration._connect_migrator()
    dbapi[1].assert_not_called()


def test_wrong_unix_identity_rejected(monkeypatch, dbapi):
    monkeypatch.undo()
    monkeypatch.setattr(migration.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="paimon-api"))
    connect = MagicMock()
    monkeypatch.setattr(migration.psycopg, "connect", connect)
    with pytest.raises(DatabaseConfigurationError):
        migration._connect_migrator()
    connect.assert_not_called()


def test_missing_libpq_support(monkeypatch, dbapi):
    monkeypatch.setattr(psycopg.pq.Conninfo, "get_defaults", lambda: [])
    with pytest.raises(DatabaseConfigurationError):
        migration._connect_migrator()
    dbapi[1].assert_not_called()


def test_unavailable_database_disposes_engine(monkeypatch):
    engine = migration.create_migration_engine()
    dispose = MagicMock(wraps=engine.dispose)
    monkeypatch.setattr(engine, "dispose", dispose)
    monkeypatch.setattr(migration, "create_migration_engine", lambda: engine)
    monkeypatch.setattr(migration.psycopg, "connect", MagicMock(side_effect=psycopg.OperationalError("internal")))
    from sqlalchemy.exc import OperationalError
    with pytest.raises(OperationalError):
        with migration.migration_connection():
            pytest.fail("No debe obtener conexión")
    dispose.assert_called_once()


@pytest.mark.parametrize("fail", [False, True])
def test_dedicated_connection_closed_and_disposed(monkeypatch, fail):
    engine = MagicMock()
    monkeypatch.setattr(migration, "create_migration_engine", lambda: engine)
    try:
        with migration.migration_connection() as connection:
            assert connection is engine.connect.return_value.__enter__.return_value
            if fail:
                raise ValueError("synthetic")
    except ValueError:
        assert fail
    engine.connect.return_value.__exit__.assert_called_once()
    engine.dispose.assert_called_once()


def test_new_physical_connection_repeats_initialization(monkeypatch):
    connections = [TransactionalConnection(), TransactionalConnection()]
    monkeypatch.setattr(migration.psycopg, "connect", MagicMock(side_effect=connections))
    for connection in connections:
        assert migration._connect_migrator() is connection
        assert connection.events.count("SET SESSION ROLE paimon_migrator") == 1
        assert connection.events.count("COMMIT") == 1
        connection.close()
    assert all(connection.closed for connection in connections)


@pytest.mark.parametrize("valid", [False, True])
def test_statement_guard_checks_role_after_boundaries(valid):
    dbapi = TransactionalConnection()
    migration.initialize_role(dbapi)
    dbapi.rollback()
    if not valid:
        dbapi.role = "paimon_migrate_login"
    connection = MagicMock()
    connection.connection.driver_connection = dbapi
    if valid:
        migration.guard_migration_statement(connection, None, "SELECT 1", None, None, False)
        connection.invalidate.assert_not_called()
    else:
        with pytest.raises(DatabaseConfigurationError):
            migration.guard_migration_statement(connection, None, "SELECT 1", None, None, False)
        connection.invalidate.assert_called_once()
    assert dbapi.events[-1] == migration.IDENTITY_SQL


def config():
    return Config(str(env.BACKEND / "alembic.ini"))


@pytest.mark.parametrize("kind", ["url", "connection", "file", "section", "x", "tag", "script", "pythonpath"])
def test_alembic_overrides_rejected(kind):
    cfg = config()
    if kind == "url":
        cfg.set_main_option("sqlalchemy.url", "postgresql://localhost/other")
    elif kind == "connection":
        cfg.attributes["connection"] = object()
    elif kind == "file":
        cfg.config_file_name = "/tmp/custom.ini"
    elif kind == "section":
        cfg.config_ini_section = "other"
    elif kind in {"x", "tag"}:
        cfg.cmd_opts = SimpleNamespace(**{kind: "external"})
    elif kind == "pythonpath":
        cfg.set_main_option("prepend_sys_path", "/tmp/other")
    else:
        cfg.set_main_option("script_location", "/tmp/other")
    with pytest.raises(CommandError):
        env.validate_alembic_config(cfg)


def test_offline_rejected_without_connection(monkeypatch):
    context = MagicMock(config=config())
    context.is_offline_mode.return_value = True
    factory = MagicMock()
    monkeypatch.setattr(env, "migration_connection", factory)
    with pytest.raises(CommandError, match="offline"):
        env.run_environment(context)
    factory.assert_not_called()
    context.configure.assert_not_called()


def test_role_ready_before_context_configuration(monkeypatch, dbapi):
    connection, _ = dbapi
    order = []

    @contextmanager
    def connected():
        migration._connect_migrator()
        order.append("ready")
        try:
            yield connection
        finally:
            connection.close()

    context = MagicMock(config=config())
    context.is_offline_mode.return_value = False

    def configure(**kwargs):
        assert connection.saved_role == "paimon_migrator"
        assert connection.events[-2:] == [migration.IDENTITY_SQL, "ROLLBACK"]
        assert kwargs["connection"] is connection
        assert kwargs["version_table_schema"] == "app"
        assert kwargs["target_metadata"] is Base.metadata
        assert kwargs["include_schemas"] is True
        assert kwargs["transaction_per_migration"] is True
        order.append("configure")

    context.configure.side_effect = configure
    context.run_migrations.side_effect = lambda: order.append("run")
    monkeypatch.setattr(env, "migration_connection", connected)
    env.run_environment(context)
    assert order == ["ready", "configure", "run"]
    assert connection.closed


def test_environment_error_is_sanitized(monkeypatch):
    context = MagicMock(config=config())
    context.is_offline_mode.return_value = False

    @contextmanager
    def unavailable():
        raise psycopg.OperationalError("sensitive synthetic detail")
        yield

    monkeypatch.setattr(env, "migration_connection", unavailable)
    with pytest.raises(CommandError) as result:
        env.run_environment(context)
    assert "sensitive" not in str(result.value)
    context.configure.assert_not_called()


def test_scope_filters_do_not_drop_unmanaged_tables():
    table = Table("synthetic", Base.metadata, Column("id", Integer, primary_key=True))
    foreign = Table("unmanaged", MetaData(schema="app"), Column("id", Integer))
    public = Table("other", MetaData(schema="public"), Column("id", Integer))
    try:
        assert env.include_name("app", "schema", {})
        assert not env.include_name(None, "schema", {})
        assert not env.include_name("public", "schema", {})
        assert env.include_name("synthetic", "table", {"schema_name": "app"})
        assert not env.include_name("unmanaged", "table", {"schema_name": "app"})
        assert env.include_object(table, table.name, "table", False, None)
        assert not env.include_object(foreign, foreign.name, "table", True, None)
        assert not env.include_object(public, public.name, "table", False, None)
    finally:
        Base.metadata.remove(table)


def test_imports_and_local_history_without_connection_or_ddl():
    import subprocess
    import sys

    script = '''
import sys
from unittest.mock import patch
import psycopg
from sqlalchemy import MetaData
with patch.object(psycopg, "connect", side_effect=AssertionError("DB")), patch.object(MetaData, "create_all", side_effect=AssertionError("DDL")):
    from app.db import migrations, base, alembic_environment, check_migrations
    assert "app.db.session" not in sys.modules
    assert set(base.Base.metadata.tables) == {"app.courses", "app.learning_units", "app.user_accounts"}
    from alembic import command
    from alembic.config import Config
    command.history(Config("alembic.ini"))
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=env.BACKEND,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    from alembic.script import ScriptDirectory
    script = ScriptDirectory.from_config(config())
    assert script.get_heads() == ["20261113_01"]
    assert script.get_revision("20261112_01").down_revision is None


def test_sqlalchemy_initialization_follows_role_commit_and_nullpool_closes(monkeypatch):
    from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

    connections = []
    stages = []

    def connect(**kwargs):
        connection = TransactionalConnection()
        connections.append(connection)
        return connection

    def initialize(dialect, sqlalchemy_connection):
        dbapi = sqlalchemy_connection.connection.driver_connection
        assert dbapi.saved_role == "paimon_migrator"
        assert "COMMIT" in dbapi.events
        stages.append("dialect initialized after role")

    # Aislar adaptación específica Psycopg, mantener lifecycle real Engine/NullPool.
    monkeypatch.setattr(PGDialect_psycopg, "on_connect", lambda dialect: None)
    monkeypatch.setattr(PGDialect_psycopg, "initialize", initialize)
    monkeypatch.setattr(migration.psycopg, "connect", connect)
    engine = migration.create_migration_engine()
    try:
        for _ in range(2):
            with engine.connect() as connection:
                assert connection.connection.driver_connection.role == "paimon_migrator"
            assert connections[-1].closed
        assert len(connections) == 2
        assert connections[0] is not connections[1]
        assert all(c.events.count("SET SESSION ROLE paimon_migrator") == 1 for c in connections)
        assert stages == ["dialect initialized after role"]
    finally:
        engine.dispose()


@pytest.mark.parametrize("privilege", [True, False])
def test_manual_checker_uses_same_connection_and_rollback(monkeypatch, capsys, privilege):
    from app.db import check_migrations

    connection = MagicMock()
    result_identity = MagicMock()
    result_identity.one.return_value = migration.EFFECTIVE_IDENTITY
    result_privilege = MagicMock()
    result_privilege.scalar_one.return_value = privilege
    connection.exec_driver_sql.side_effect = [result_identity, result_privilege, result_identity]

    @contextmanager
    def connected():
        try:
            yield connection
        finally:
            connection.close()

    monkeypatch.setattr(check_migrations, "migration_connection", connected)
    assert check_migrations.main() == (0 if privilege else 1)
    connection.close.assert_called_once()
    if privilege:
        connection.rollback.assert_called_once()
        assert "rol tras rollback=OK" in capsys.readouterr().out
        assert [call.args[0] for call in connection.exec_driver_sql.call_args_list] == [
            migration.IDENTITY_SQL, migration.CREATE_PRIVILEGE_SQL, migration.IDENTITY_SQL,
        ]
    else:
        assert "ERROR" in capsys.readouterr().out
