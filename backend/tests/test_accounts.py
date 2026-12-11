"""Cuentas sintéticas: HTTP/Argon2 y transacciones con dobles, sin DB ni CASA."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock
import uuid

from argon2 import PasswordHasher, Type, extract_parameters
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.dialects import postgresql

from app.main import app
from app.web import security
from app.web.accounts import (AccountConflict, AccountPasswords, AccountStore, AccountUnavailable,
                              Credentials, Principal, normalize_username)
from app.db.accounts import UserAccount
from test_web_demo import (client, configured, model, password_hash, sandbox,
                           BODY, COOKIE, PASSWORD, ORIGIN, login, authenticated)


class MemoryStore:
    """Solo fixture: en producción no hay fallback en memoria."""
    def __init__(self):
        self.rows = {}
    def create(self, username, password_hash):
        if username in self.rows:
            raise AccountConflict
        principal = Principal(str(uuid.uuid4()), username)
        self.rows[username] = Credentials(principal, password_hash)
        return principal
    def find(self, username):
        return self.rows.get(username)


@pytest.fixture(autouse=True)
def accounts(monkeypatch, sandbox, configured):
    store = MemoryStore()
    monkeypatch.setattr(security, "AccountStore", lambda: store)
    monkeypatch.setenv("PAIMON_DEMO_ACCOUNTS_ENABLED", "true")
    return store


def register(client, username="student_one", **changes):
    return client.post("/demo/register", json=dict(username=username, password=PASSWORD,
                       password_confirmation=PASSWORD, **changes))


def account_login(client, username="student_one", password=PASSWORD):
    return client.post("/demo/account/login", json={"username": username, "password": password})


def test_registration_hash_login_profile_and_logout(client, accounts, caplog):
    result = register(client, "Student_One")
    assert result.status_code == 201 and result.json() == {"registered": True, "username": "student_one"}
    row = accounts.rows["student_one"]
    assert row.principal.role == "student"
    assert row.password_hash != PASSWORD and PasswordHasher().verify(row.password_hash, PASSWORD)
    assert extract_parameters(row.password_hash).type == Type.ID
    assert client.get("/demo/profile").status_code == 401  # No auto-login.
    result = account_login(client)
    assert result.status_code == 200
    data = result.json()
    assert data["user"] == {"id": row.principal.id, "username": "student_one", "role": "student"}
    cookie = result.headers["set-cookie"].lower()
    assert all(value in cookie for value in ["httponly", "secure", "samesite=strict"])
    assert client.get("/demo/profile").json() == data["user"]
    headers = {"X-CSRF-Token": data["csrf_token"]}
    assert client.post("/demo/ask", json=BODY, headers=headers).status_code == 200
    assert client.post("/demo/logout", json={}, headers=headers).status_code == 200
    assert client.get("/demo/profile").status_code == 401
    assert PASSWORD not in caplog.text and row.password_hash not in caplog.text


def test_registration_disabled_by_default_without_db(client, monkeypatch, accounts):
    settings = app.state.demo_runtime.settings
    app.state.demo_runtime.settings = replace(settings, accounts_enabled=False)
    assert client.get("/demo/config").json() == {"registration_enabled": False}
    assert client.post("/demo/register", json={}).status_code == 404
    assert client.post("/demo/account/login", json={}).status_code == 404
    assert not accounts.rows
    assert login(client).status_code == 200  # Acceso anterior conservado.


def test_duplicates_case_insensitive_and_no_hash_exposure(client, accounts):
    assert register(client).status_code == 201
    duplicate = register(client, "STUDENT_ONE")
    assert duplicate.status_code == 409
    assert "password" not in duplicate.text and accounts.rows["student_one"].password_hash not in duplicate.text
    assert len(accounts.rows) == 1


@pytest.mark.parametrize("changes", [
    {"role": "admin"}, {"role": "student"}, {"is_admin": True}, {"email": "unused@example.invalid"},
    {"username": "../root"}, {"username": "x';select"}, {"username": "<script>"},
    {"password": "short", "password_confirmation": "short"},
    {"password": " " * 16, "password_confirmation": " " * 16},
    {"password_confirmation": "DifferentPassword_OnlyTest"},
    {"password": "z" * 257},
    {"password": "synthetic-test-" + chr(0xD800)},
    {"password": "synthetic-test-" + chr(0)},
])
def test_invalid_registration_and_privileged_fields_rejected(client, accounts, changes):
    body = {"username": "student_one", "password": PASSWORD, "password_confirmation": PASSWORD}
    body.update(changes)
    response = client.post("/demo/register", content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and "input" not in response.text
    assert not accounts.rows


@pytest.mark.parametrize("username,password", [("missing", PASSWORD), ("student_one", "WrongPasswordTest_12345")])
def test_login_errors_generic_and_no_session(client, username, password):
    assert register(client).status_code == 201
    result = account_login(client, username, password)
    assert result.status_code == 401 and result.json()["detail"] == "Usuario o contraseña incorrectos"
    assert client.get("/demo/session").status_code == 401


def test_shared_login_and_account_sessions_rotate_without_changing_credentials(client):
    assert register(client).status_code == 201
    assert login(client).status_code == 200
    old = client.cookies.get(COOKIE)
    result = account_login(client)
    assert result.status_code == 200 and app.state.demo_runtime.session(old) is None
    personal_id = client.cookies.get(COOKIE)
    assert login(client).status_code == 200
    assert app.state.demo_runtime.session(personal_id) is None
    assert client.get("/demo/profile").json()["role"] == "demo"


def test_user_isolation_and_csrf_binding(client):
    assert register(client, "student_one").status_code == 201
    assert register(client, "student_two").status_code == 201
    one = account_login(client, "student_one").json()
    old_cookie = client.cookies.get(COOKIE)
    two = account_login(client, "student_two").json()
    second_cookie = client.cookies.get(COOKIE)
    assert one["user"]["id"] != two["user"]["id"]
    assert app.state.demo_runtime.session(old_cookie) is None
    assert client.get("/demo/profile").json()["username"] == "student_two"
    assert client.post("/demo/ask", json=BODY, headers={"X-CSRF-Token": one["csrf_token"]}).status_code == 403
    # Cookie falsificada o un ID de usuario no son una sesión.
    client.cookies.set(COOKIE, one["user"]["id"], domain="localhost.local", path="/demo")
    assert client.get("/demo/profile").status_code == 401
    assert app.state.demo_runtime.session(second_cookie).principal.username == "student_two"


def test_account_authentication_rate_limit(client):
    for _ in range(5):
        assert account_login(client).status_code == 401
    assert register(client).status_code == 429


def test_origin_body_limit_and_profile_protection(client):
    assert client.get("/demo/profile").status_code == 401
    assert client.post("/demo/register", json={}, headers={"Origin": "http://evil.invalid"}).status_code == 403
    assert client.post("/demo/register", content=b" " * 8193, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.post("/demo/register", content="username=a", headers={"Content-Type": "text/plain"}).status_code == 415


@pytest.mark.parametrize("operation", ["find", "create"])
def test_unavailable_database_controlled_no_fallback(client, accounts, monkeypatch, operation):
    def unavailable(*args):
        raise AccountUnavailable
    monkeypatch.setattr(accounts, operation, unavailable)
    response = account_login(client) if operation == "find" else register(client)
    assert response.status_code == 503 and "sql" not in response.text.lower()
    assert not client.cookies.get(COOKIE)


def test_argon_concurrency_is_bounded(client):
    passwords = app.state.demo_runtime.passwords
    assert passwords.slots.acquire(False) and passwords.slots.acquire(False)
    try:
        assert register(client).status_code == 429
    finally:
        passwords.slots.release()
        passwords.slots.release()


def test_role_from_store_not_privileged_login(client, accounts):
    accounts.create("bad_role", AccountPasswords().hash(PASSWORD))
    old = accounts.rows["bad_role"]
    accounts.rows["bad_role"] = Credentials(replace(old.principal, role="admin"), old.password_hash)
    assert account_login(client, "bad_role").status_code == 401


def store_double():
    store = AccountStore()
    session = MagicMock()
    context = MagicMock()
    context.__enter__.return_value = session
    factory = MagicMock(return_value=context)
    store.factory = factory
    return store, session, context


def test_store_transactions_and_bound_query():
    store, session, context = store_double()
    session.scalar.return_value = UserAccount(id=uuid.uuid4(), username="student_one",
                                             password_hash="synthetic", role="student")
    credentials = store.find("student_one")
    assert credentials.principal.username == "student_one"
    query = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "student_one" not in str(query) and "student_one" in query.params.values()
    session.begin.assert_called_once()
    context.__exit__.assert_called_once()
    store, session, context = store_double()
    created = store.create("student_one", "synthetic-hash")
    row = session.add.call_args.args[0]
    assert row.role == "student" and row.username == "student_one" and str(row.id) == created.id
    session.begin.assert_called_once()
    context.__exit__.assert_called_once()


@pytest.mark.parametrize("exc,error", [
    (IntegrityError("synthetic", {}, Exception()), AccountConflict),
    (OperationalError("synthetic", {}, Exception()), AccountUnavailable),
])
def test_store_error_closes_transaction_without_leaking(exc, error):
    store, session, context = store_double()
    session.begin.return_value.__exit__.side_effect = exc
    with pytest.raises(error) as caught:
        store.create("student_one", "synthetic-hash")
    assert "synthetic" not in str(caught.value)
    context.__exit__.assert_called_once()


def test_accounts_revision_matches_metadata_no_ddl(monkeypatch):
    from test_models import RecordingOperations, table_signature
    path = Path(__file__).parents[1] / "alembic/versions/20261113_01_user_accounts.py"
    spec = importlib.util.spec_from_file_location("account_revision", path)
    revision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision)
    operations = RecordingOperations()
    monkeypatch.setattr(revision, "op", operations)
    revision.upgrade()
    assert revision.revision == "20261113_01" and revision.down_revision == "20261112_01"
    assert operations.calls == [("create", "app", "user_accounts")]
    # Python uuid/default de rol se aplican en runtime, no son DDL.
    table = UserAccount.__table__
    actual = operations.metadata.tables["app.user_accounts"]
    assert [(c.name, str(c.type), c.nullable) for c in actual.columns] == [
        (c.name, str(c.type), c.nullable) for c in table.columns]
    assert {c.name for c in actual.constraints} == {c.name for c in table.constraints}
    with pytest.raises(RuntimeError):
        revision.downgrade()
    assert operations.calls == [("create", "app", "user_accounts")]


def test_accounts_defaults_and_configuration_validation(configured, monkeypatch):
    from app.core.config import get_demo_settings, get_tutor_settings
    monkeypatch.delenv("PAIMON_DEMO_ACCOUNTS_ENABLED")
    assert not get_demo_settings(get_tutor_settings()).accounts_enabled
    monkeypatch.setenv("PAIMON_DEMO_ACCOUNTS_ENABLED", "anything")
    with pytest.raises(ValueError):
        get_demo_settings(get_tutor_settings())


def test_independent_browsers_cannot_read_other_identity(client):
    from fastapi.testclient import TestClient
    assert register(client, "student_one").status_code == 201
    assert register(client, "student_two").status_code == 201
    first = account_login(client, "student_one").json()
    # Sin un segundo lifespan: dos navegadores sobre el mismo runtime/proceso.
    other = TestClient(app, base_url="https://localhost:18765", client=("127.0.0.1", 234),
                       headers={"Origin": ORIGIN})
    try:
        second = account_login(other, "student_two").json()
        assert client.get("/demo/profile").json() == first["user"]
        assert other.get("/demo/profile").json() == second["user"]
        assert other.get("/demo/profile/" + first["user"]["id"]).status_code == 404
        assert client.post("/demo/logout", json={}, headers={"X-CSRF-Token": second["csrf_token"]}).status_code == 403
        assert other.post("/demo/logout", json={}, headers={"X-CSRF-Token": second["csrf_token"]}).status_code == 200
        assert client.get("/demo/profile").json() == first["user"]
    finally:
        other.close()


def test_account_session_expiration_and_global_attempt_budget(client, monkeypatch):
    from types import SimpleNamespace
    now = [1000.0]
    monkeypatch.setattr(security, "time", SimpleNamespace(monotonic=lambda: now[0]))
    assert register(client).status_code == 201
    assert account_login(client).status_code == 200
    now[0] += 901
    assert client.get("/demo/profile").status_code == 401
    runtime = app.state.demo_runtime
    for number in range(20):
        runtime.account_attempt("synthetic-peer-" + str(number))
    with pytest.raises(security.LoginLimited):
        runtime.account_attempt("next-peer")
    now[0] += 61
    runtime.account_attempt("next-peer")
