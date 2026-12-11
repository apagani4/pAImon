"""Demo HTTP con sesiones y puente ASGI real, corpus/modelo sintéticos y sin red."""

from dataclasses import fields
import json
from pathlib import Path
import socket
from types import SimpleNamespace

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import pytest

from app.api import tutor_dependencies
from app.content.chunking import Chunk
from app.content.importer import EXCLUSIONS
from app.content.ollama import OllamaError, OllamaGeneration
from app.content.search import LexicalSearch
from app.core.config import get_demo_settings, get_tutor_settings
from app.db.session import engine
from app.main import app
from app.web import security
from app.web.security import COOKIE

API_TOKEN = "SyntheticOnly_Internal_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijk"
PASSWORD = "OnlyForTests_Demo.Password_2026!"
ORIGIN = "http://localhost:18765"
BODY = {"question": "Què és un tallafocs?", "course_code": "IC10", "module_code": "0226", "ra": "RA4", "language": "ca"}


@pytest.fixture(scope="session")
def password_hash():
    return PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1).hash(PASSWORD)


@pytest.fixture(autouse=True)
def sandbox(monkeypatch):
    import os
    for key in tuple(os.environ):
        if key.startswith(("PAIMON_TUTOR_", "PAIMON_DEMO_")):
            monkeypatch.delenv(key)
    def forbidden(*args, **kwargs):
        raise AssertionError("IO externo prohibido")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(engine, "connect", forbidden)


@pytest.fixture
def configured(monkeypatch, password_hash):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", API_TOKEN)
    monkeypatch.setenv("PAIMON_DEMO_ENABLED", "true")
    monkeypatch.setenv("PAIMON_DEMO_PASSWORD_HASH", password_hash)


@pytest.fixture
def model(monkeypatch):
    chunks = []
    for ra in ("RA1", "RA2", "RA3", "RA4"):
        text = "firewall DATA_ONLY_NOT_IN_BROWSER"
        chunks.append(Chunk(ra, "doc-" + ra, "IC10", "0226", ra, "synthetic://source",
                            ra + ".md", "sha-test", "Títol sintètic", ("Apartat",),
                            0, 0, len(text), text, False))
    # Exclusiones ejercidas antes de indexar y antes del contexto, sin leer archivos.
    for i, name in enumerate(EXCLUSIONS):
        from dataclasses import replace
        chunks.append(replace(chunks[-1], id="excluded" + str(i), relative_path=name))
    index = LexicalSearch(chunks)
    calls, loads = [], []
    def load(path):
        loads.append(path)
        return index, None
    def generate(self, context):
        calls.append(context)
        return OllamaGeneration(self.config.model, "Resposta sintètica [" + context.references[0].citation_id + "]", False)
    monkeypatch.setattr(tutor_dependencies, "load_index", load)
    monkeypatch.setattr(tutor_dependencies.OllamaClient, "chat", generate)
    return calls, loads


@pytest.fixture
def client(configured, model):
    # HTTPS en httpx para que su CookieJar envíe Secure; el navegador usa la
    # excepción localhost de Secure sobre HTTP. No estamos creando TLS o sockets.
    with TestClient(app, base_url="https://localhost:18765", client=("127.0.0.1", 1234), headers={"Origin": ORIGIN}) as value:
        yield value


def login(client, password=PASSWORD):
    return client.post("/demo/login", json={"password": password})


def authenticated(client):
    response = login(client)
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def test_demo_default_disabled():
    with TestClient(app) as client:
        for path in ("/", "/demo", "/demo/assets/app.js", "/demo/session"):
            assert client.get(path).status_code == 404
        assert client.post("/demo/login", json={"password": PASSWORD}).status_code == 404
        assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("variable,value", [
    ("PAIMON_DEMO_ENABLED", "yes"), ("PAIMON_DEMO_PASSWORD_HASH", ""),
    ("PAIMON_DEMO_PASSWORD_HASH", "invalid"), ("PAIMON_DEMO_ORIGIN", "http://127.0.0.1:18765"),
    ("PAIMON_DEMO_ORIGIN", "http://outside.invalid:18765"),
    ("PAIMON_DEMO_ORIGIN", "http://localhost:18765/path"),
    ("PAIMON_DEMO_SESSION_TTL", "0"), ("PAIMON_DEMO_SESSION_TTL", "3601"),
])
def test_unsafe_demo_configuration_refuses_startup(configured, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pytest.fail("Debe rechazar configuración")


def test_demo_requires_api_and_independent_password(configured, monkeypatch):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "false")
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_DEMO_PASSWORD_HASH", PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1).hash(API_TOKEN))
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


def test_settings_hide_hash(configured, password_hash):
    settings = get_demo_settings(get_tutor_settings())
    assert PASSWORD not in repr(settings) and password_hash not in repr(settings)
    assert settings.session_ttl == 900 and settings.origin == ORIGIN


def test_page_assets_security_headers_and_no_credentials(client, password_hash):
    for path in ("/demo", "/demo/assets/app.js", "/demo/assets/style.css"):
        response = client.get(path)
        assert response.status_code == 200
        assert API_TOKEN not in response.text and PASSWORD not in response.text and password_hash not in response.text
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert "'unsafe-inline'" not in response.headers["content-security-policy"]
        assert "access-control-allow-origin" not in response.headers
    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/demo/assets/security.py").status_code == 404
    html = client.get("/demo").text
    assert "pAImon" in html and "0226" in html and "RA4" in html and "maxlength=\"2000\"" in html


def test_correct_login_cookie_and_ephemeral_session(client):
    response = login(client)
    assert response.status_code == 200
    assert response.json()["authenticated"]
    assert set(response.json()) == {"authenticated", "csrf_token", "expires_in", "user"}
    cookie = response.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/demo", "Max-Age=900"):
        assert attribute in cookie
    assert API_TOKEN not in cookie and PASSWORD not in cookie
    assert client.get("/demo/session").json()["csrf_token"] == response.json()["csrf_token"]
    assert API_TOKEN not in response.text
    sessions = app.state.demo_runtime._sessions
    assert len(sessions) == 1
    assert set(field.name for field in fields(next(iter(sessions.values())))) == {"csrf", "expires", "principal"}
    assert client.cookies.get(COOKIE) not in sessions


def test_wrong_password_and_login_rate_limit(client):
    for _ in range(5):
        response = login(client, "Wrong_Demo_Password_12345")
        assert response.status_code == 401
    limited = login(client)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    assert not app.state.demo_runtime._sessions


def test_unauthenticated_and_invalid_session_rejected(client, model):
    for path in ("/demo/ask", "/demo/logout"):
        assert client.post(path, json=BODY).status_code == 401
    assert client.get("/demo/session").status_code == 401
    client.cookies.set(COOKIE, "invented-session", domain="localhost.local", path="/demo")
    assert client.post("/demo/ask", json=BODY).status_code == 401
    assert not model[0] and not model[1]


def test_logout_revokes_server_session_and_clears_cookie(client):
    headers = authenticated(client)
    session_id = client.cookies.get(COOKIE)
    response = client.post("/demo/logout", json={}, headers=headers)
    assert response.status_code == 200 and not response.json()["authenticated"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert app.state.demo_runtime.session(session_id) is None
    assert client.post("/demo/ask", json=BODY, headers=headers).status_code == 401


def test_expired_session_rejected(client, monkeypatch, model):
    now = [1000.0]
    monkeypatch.setattr(security, "time", SimpleNamespace(monotonic=lambda: now[0]))
    headers = authenticated(client)
    now[0] += 901
    assert client.get("/demo/session").status_code == 401
    assert client.post("/demo/ask", json=BODY, headers=headers).status_code == 401
    assert not model[0]


@pytest.mark.parametrize("path", ["/demo/ask", "/demo/logout"])
@pytest.mark.parametrize("value", [None, "wrong"])
def test_csrf_required(client, model, path, value):
    authenticated(client)
    response = client.post(path, json=BODY, headers={"X-CSRF-Token": value} if value else {})
    assert response.status_code == 403 and not model[0]


def test_csrf_is_bound_to_session_and_session_rotates(client):
    headers = authenticated(client)
    old_id = client.cookies.get(COOKIE)
    new = login(client).json()
    assert old_id != client.cookies.get(COOKIE)
    assert app.state.demo_runtime.session(old_id) is None
    assert client.post("/demo/ask", json=BODY, headers=headers).status_code == 403
    assert client.post("/demo/ask", json=BODY, headers={"X-CSRF-Token": new["csrf_token"]}).status_code == 200


@pytest.mark.parametrize("headers", [{"Origin": "http://evil.invalid"}, {"Origin": "null"},
                                     {"Sec-Fetch-Site": "cross-site"}, {"Host": "evil.invalid"}])
def test_origin_host_and_cross_site_rejected(client, headers, model):
    response = client.post("/demo/login", json={"password": PASSWORD}, headers=headers)
    assert response.status_code == 403 and not model[0]


def test_no_origin_or_non_json_login_is_rejected(client):
    request = client.build_request("POST", "/demo/login", json={"password": PASSWORD})
    del request.headers["origin"]
    assert client.send(request).status_code == 403
    assert client.post("/demo/login", content="password=x", headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 415


def test_nonloopback_peer_rejected(configured, model):
    with TestClient(app, base_url="https://localhost:18765", client=("100.99.51.23", 123), headers={"Origin": ORIGIN}) as client:
        assert client.get("/demo").status_code == 403


@pytest.mark.parametrize("language", ["ca", "es"])
@pytest.mark.parametrize("ra", ["RA1", "RA2", "RA3", "RA4"])
def test_question_roles_and_api_authenticated_inside_server(client, monkeypatch, model, language, ra):
    from secrets import compare_digest
    checks = []
    def record(received, expected):
        checks.append(received)
        return compare_digest(received, expected)
    monkeypatch.setattr(tutor_dependencies, "compare_digest", record)
    headers = authenticated(client)
    response = client.post("/demo/ask", json={**BODY, "ra": ra, "language": language}, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "GENERATED" and data["ra"] == ra and data["language"] == language
    assert data["cited_references"] and data["cited_references"][0]["learning_outcome_code"] == ra
    assert data["warnings"] == []
    assert API_TOKEN.encode() in checks  # La llamada pasó por auth de J.
    assert API_TOKEN not in response.text and "DATA_ONLY_NOT_IN_BROWSER" not in response.text
    assert all(p.learning_outcome_code == ra for p in model[0][0].passages)
    assert client.post("/internal/tutor/ask", json=BODY).status_code == 401  # Cookie no sustituye token J.


def test_several_questions_independent_no_conversation_store(client, model):
    headers = authenticated(client)
    for text in ("firewall", "què és un tallafocs?"):
        assert client.post("/demo/ask", json={**BODY, "question": text}, headers=headers).status_code == 200
    assert len(model[0]) == 2 and len(model[1]) == 1
    assert model[0][1].question == "què és un tallafocs?"
    assert "firewall" not in model[0][1].question
    assert not hasattr(app.state.demo_runtime, "history")


@pytest.mark.parametrize("code,status", [("UNAVAILABLE", 503), ("TIMEOUT", 504), ("INVALID_JSON", 502)])
def test_ollama_errors_safely_proxied(client, monkeypatch, code, status):
    def fail(self, context):
        raise OllamaError(code)
    monkeypatch.setattr(tutor_dependencies.OllamaClient, "chat", fail)
    response = client.post("/demo/ask", json=BODY, headers=authenticated(client))
    assert response.status_code == status
    assert response.json()["status"] == "OLLAMA_ERROR" and response.json()["error_code"] == code
    assert response.json()["text"] == "" and API_TOKEN not in response.text


def test_no_context_and_citation_warnings(client, monkeypatch, model):
    headers = authenticated(client)
    response = client.post("/demo/ask", json={**BODY, "question": "zzzznone"}, headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "NO_CONTEXT"
    assert not model[0]
    monkeypatch.setattr(tutor_dependencies.OllamaClient, "chat", lambda self, context: OllamaGeneration(self.config.model, "Sintètic [src-fake]", False))
    response = client.post("/demo/ask", json=BODY, headers=headers)
    assert response.json()["status"] == "GENERATED_WITH_WARNINGS"
    assert not response.json()["cited_references"] and response.json()["warnings"]


def test_busy_service(client):
    headers = authenticated(client)
    app.state.tutor_runtime._lock.acquire()
    try:
        response = client.post("/demo/ask", json=BODY, headers=headers)
        assert response.status_code == 429 and "ocupado" in response.json()["detail"]
    finally:
        app.state.tutor_runtime._lock.release()


@pytest.mark.parametrize("changes", [{"model": "other"}, {"source_root": "/etc/passwd"},
                                      {"ollama_url": "http://other"}, {"question": ""},
                                      {"question": "x" * 2001}, {"language": "en"}, {"ra": "RA0"}])
def test_client_cannot_override_server_configuration(client, changes):
    response = client.post("/demo/ask", json={**BODY, **changes}, headers=authenticated(client))
    assert response.status_code == 422 and "input" not in response.json()
    assert API_TOKEN not in response.text


def test_invalid_login_payload_not_echoed(client):
    password = "PRIVATE_DO_NOT_ECHO" * 40
    response = client.post("/demo/login", json={"password": password})
    assert response.status_code == 422 and "PRIVATE_DO_NOT_ECHO" not in response.text


def test_xss_data_is_json_and_frontend_uses_text_sinks(client, monkeypatch):
    malicious = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
    monkeypatch.setattr(tutor_dependencies.OllamaClient, "chat", lambda self, context: OllamaGeneration(self.config.model, malicious, False))
    response = client.post("/demo/ask", json={**BODY, "question": "firewall " + malicious}, headers=authenticated(client))
    assert response.json()["text"] == malicious
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["x-content-type-options"] == "nosniff"
    js = client.get("/demo/assets/app.js").text
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "localStorage", "sessionStorage"):
        assert unsafe not in js
    assert "paragraph.textContent = text" in js and "name.textContent" in js
    assert "controller.abort()" in js and "finally" in js and "setPending(false)" in js
    assert "createElement(\"a\")" not in js
    assert "[font " in js  # IDs largos solo en detalles de referencia.


def test_no_payload_secrets_in_logs_or_assets(client, caplog, password_hash):
    headers = authenticated(client)
    client.post("/demo/ask", json=BODY, headers=headers)
    for private in (API_TOKEN, PASSWORD, password_hash, BODY["question"], "Resposta sintètica"):
        assert private not in caplog.text
        assert private not in client.get("/demo").text
    assert "/internal/tutor/ask" not in client.get("/demo/assets/app.js").text


def test_cleanup_releases_sessions_after_lifespan(configured, model):
    with TestClient(app, base_url="https://localhost:18765", client=("127.0.0.1", 123), headers={"Origin": ORIGIN}) as client:
        authenticated(client)
        runtime = app.state.demo_runtime
        assert runtime._sessions
    assert not runtime._sessions and not runtime._attempts
    assert not hasattr(app.state, "demo_runtime")


def test_html_has_unique_controls_and_only_local_assets(client):
    from html.parser import HTMLParser
    class Inventory(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids, self.assets = [], []
        def handle_starttag(self, tag, attributes):
            attrs = dict(attributes)
            if "id" in attrs:
                self.ids.append(attrs["id"])
            if tag == "script":
                self.assets.append(attrs.get("src", ""))
            if tag == "link":
                self.assets.append(attrs.get("href", ""))
    inventory = Inventory()
    inventory.feed(client.get("/demo").text)
    assert len(inventory.ids) == len(set(inventory.ids))
    assert set(inventory.assets) == {"/demo/assets/app.js", "/demo/assets/style.css"}
    import re
    js = client.get("/demo/assets/app.js").text
    assert set(re.findall(r'byId\("([\w-]+)"\)', js)).issubset(inventory.ids)
    css = client.get("/demo/assets/style.css").text
    assert "max-width:650px" in css and "prefers-reduced-motion" in css and ":focus-visible" in css


def test_login_limit_recovers_after_window(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(security, "time", SimpleNamespace(monotonic=lambda: now[0]))
    for _ in range(5):
        assert login(client, "Wrong_Demo_Password_12345").status_code == 401
    assert login(client).status_code == 429
    now[0] += 61
    assert login(client).status_code == 200


def test_excessive_argon_parameters_rejected_before_hashing(configured, monkeypatch, password_hash):
    monkeypatch.setenv("PAIMON_DEMO_PASSWORD_HASH", password_hash.replace("m=19456", "m=1048576"))
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


def test_expiration_during_inference_does_not_return_generated_text(client, model, monkeypatch):
    headers = authenticated(client)
    def revoke(self, context):
        app.state.demo_runtime.close()
        return OllamaGeneration(self.config.model, "PRIVATE_GENERATED_NOT_RETURNED", False)
    monkeypatch.setattr(tutor_dependencies.OllamaClient, "chat", revoke)
    response = client.post("/demo/ask", json=BODY, headers=headers)
    assert response.status_code == 401 and "PRIVATE_GENERATED_NOT_RETURNED" not in response.text


def test_forms_never_put_password_in_url_if_javascript_unavailable(client):
    from html.parser import HTMLParser
    forms = []
    class Forms(HTMLParser):
        def handle_starttag(self, tag, attributes):
            if tag == "form":
                forms.append(dict(attributes))
    parser = Forms()
    parser.feed(client.get("/demo").text)
    assert forms and all(form.get("method") == "post" for form in forms)
    assert all(form["action"].startswith("/demo/") for form in forms)
    response = client.post("/demo/login", content="password=PRIVATE_VALUE", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status_code == 415 and "PRIVATE_VALUE" not in response.text
