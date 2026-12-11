"""API interna con tutor real y dependencias sintéticas; sin DB, corpus real o red."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import socket
from threading import Event, get_ident

from fastapi.testclient import TestClient
import pytest

from app.api import tutor_dependencies as dependencies
from app.content.chunking import Chunk
from app.content.ollama import OllamaError, OllamaGeneration
from app.content.importer import EXCLUSIONS
from app.core.config import TUTOR_AUTHORIZED_SOURCE, get_tutor_settings
from app.db.session import engine
from app.main import app
from app.content.search import LexicalSearch

TOKEN = "SyntheticTestOnly_0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZ-abcdefghijk"
BODY = {"question": "Què és un tallafocs?", "course_code": "IC10", "module_code": "0226", "ra": "RA4", "language": "ca"}
HEADERS = {"Authorization": "Bearer " + TOKEN}
PATH = "/internal/tutor/ask"


def make_chunk(identifier="a", ra="RA4"):
    text = "firewall dada sintètica UNIQUE_PRIVATE_BODY"
    return Chunk(identifier, "doc-" + identifier, "IC10", "0226", ra, "synthetic://source",
                 identifier + ".md", "test-sha", "Títol", ("Apartat",), 0, 0, len(text), text, False)


@pytest.fixture(autouse=True)
def controlled_environment(monkeypatch):
    import os
    for key in tuple(os.environ):
        if key.startswith("PAIMON_TUTOR_"):
            monkeypatch.delenv(key)
    def forbidden(*args, **kwargs):
        raise AssertionError("Servicio externo prohibido")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(engine, "connect", forbidden)


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", TOKEN)


@pytest.fixture
def corpus(monkeypatch):
    index = LexicalSearch([make_chunk(), make_chunk("ra1", "RA1"), make_chunk("ra2", "RA2"), make_chunk("ra3", "RA3")])
    loads, calls, worker_threads = [], [], []
    def load(path):
        assert path == TUTOR_AUTHORIZED_SOURCE
        loads.append(path)
        worker_threads.append(get_ident())
        return index, None
    def chat(self, context):
        calls.append(context)
        worker_threads.append(get_ident())
        assert all(p.learning_outcome_code == context.filters.learning_outcome_code for p in context.passages)
        citation = context.references[0].citation_id
        return OllamaGeneration(self.config.model, f"Resposta sintètica [{citation}]", False)
    monkeypatch.setattr(dependencies, "load_index", load)
    monkeypatch.setattr(dependencies.OllamaClient, "chat", chat)
    return loads, calls, worker_threads


def test_disabled_by_default_no_import_or_inference(corpus):
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers=HEADERS)
        assert response.status_code == 404
        assert client.get("/health").json() == {"status": "ok"}
    assert not corpus[0] and not corpus[1]


@pytest.mark.parametrize("authorization", [None, "Bearer wrong", "Basic " + TOKEN, "Bearer", "Bearer " + "x" * 300])
def test_authentication_required_before_resource_load(enabled, corpus, authorization):
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers={"Authorization": authorization} if authorization else {})
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert TOKEN not in response.text and BODY["question"] not in response.text
    assert not corpus[0] and not corpus[1]


@pytest.mark.parametrize("token", ["", "short", "a" * 64, "placeholder-secret-do-not-use", "x y" * 30])
def test_invalid_secret_refuses_startup(monkeypatch, token, corpus):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", token)
    with pytest.raises(RuntimeError, match="Configuración del tutor privado incompatible"):
        with TestClient(app):
            pytest.fail("No habilitar configuración insegura")
    assert not corpus[0] and not corpus[1]


@pytest.mark.parametrize("variable,value", [
    ("PAIMON_TUTOR_ENABLED", "yes"), ("PAIMON_TUTOR_SOURCE_ROOT", "/tmp/other"),
    ("PAIMON_TUTOR_SOURCE_ROOT", "relative/path"),
    ("PAIMON_TUTOR_OLLAMA_URL", "http://100.71.123.30:11434"),
    ("PAIMON_TUTOR_OLLAMA_URL", "http://localhost:11435"),
    ("PAIMON_TUTOR_MODEL", "bad\nmodel"),
])
def test_unsafe_settings_refuse_startup(enabled, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pytest.fail("Configuración incompatible")


def test_config_secret_repr_defaults_and_disabled_ignores_unused_invalid_config(enabled, monkeypatch):
    settings = get_tutor_settings()
    assert TOKEN not in repr(settings)
    assert settings.source_root == TUTOR_AUTHORIZED_SOURCE
    assert settings.ollama.url == "http://127.0.0.1:11435" and settings.ollama.model == "qwen3.5:9b"
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "false")
    monkeypatch.setenv("PAIMON_TUTOR_OLLAMA_URL", "http://outside.invalid")
    assert not get_tutor_settings().enabled


@pytest.mark.parametrize("language", ["ca", "es"])
@pytest.mark.parametrize("ra", ["RA1", "RA2", "RA3", "RA4"])
def test_valid_request_contract_and_ra(enabled, corpus, language, ra):
    with TestClient(app) as client:
        response = client.post(PATH, json={**BODY, "language": language, "ra": ra}, headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "GENERATED" and data["question"] == BODY["question"]
    assert data["course_code"] == "IC10" and data["module_code"] == "0226" and data["ra"] == ra
    assert data["language"] == language and data["model"] == "qwen3.5:9b"
    assert data["text"].startswith("Resposta sintètica") and data["cited_references"]
    assert not data["warnings"] and data["error_code"] is None
    assert {ref["learning_outcome_code"] for ref in data["cited_references"]} == {ra}
    assert set(data) == {"status", "question", "course_code", "module_code", "ra", "language", "model", "text", "cited_references", "warnings", "error_code"}
    for private in ("UNIQUE_PRIVATE_BODY", "passages", "context_characters", "source_root", "source_repository", "source_sha256", "available_references", TOKEN):
        assert private not in response.text
    assert corpus[1][0].filters.language == language


def test_index_is_lazy_cached_and_released_after_lifespan(enabled, corpus):
    with TestClient(app) as client:
        assert not corpus[0]
        runtime = app.state.tutor_runtime
        for _ in range(2):
            assert client.post(PATH, json=BODY, headers=HEADERS).status_code == 200
        assert len(corpus[0]) == 1 and len(corpus[1]) == 2
        assert runtime._index is not None
    assert runtime._index is None and not hasattr(app.state, "tutor_runtime")
    with TestClient(app) as client:
        client.post(PATH, json=BODY, headers=HEADERS)
    assert len(corpus[0]) == 2


@pytest.mark.parametrize("updates", [
    {"question": ""}, {"question": " \n\t"}, {"question": "x" * 2001}, {"question": 123},
    {"question": "bad\x00value"}, {"language": "en"}, {"language": "CA"}, {"ra": "RA0"},
    {"ra": "RA5"}, {"course_code": "OTHER"}, {"module_code": "OTHER"}, {"module_code": 226},
    {"source_root": "/etc/passwd"}, {"ollama_url": "http://other.invalid"}, {"model": "other"},
    {"max_chars": 9999999}, {"token": "not-an-auth-header"},
])
def test_strict_parameters_safe_validation_errors(enabled, corpus, updates):
    with TestClient(app) as client:
        response = client.post(PATH, json={**BODY, **updates}, headers=HEADERS)
    assert response.status_code == 422 and response.json() == {"detail": "Solicitud de tutor no válida"}
    assert not corpus[0] and not corpus[1]


def test_invalid_json_and_missing_fields_do_not_echo_body(enabled, corpus):
    with TestClient(app) as client:
        response = client.post(PATH, content='{"question":"PRIVATE_INPUT",', headers={**HEADERS, "Content-Type": "application/json"})
        assert response.status_code == 422 and "PRIVATE_INPUT" not in response.text
        assert client.post(PATH, json={}, headers=HEADERS).status_code == 422
    assert not corpus[0]


def test_no_context_does_not_call_ollama(enabled, corpus):
    with TestClient(app) as client:
        response = client.post(PATH, json={**BODY, "question": "zzzzmissing"}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["status"] == "NO_CONTEXT" and response.json()["text"] == ""
    assert response.json()["cited_references"] == []
    assert not corpus[1]


@pytest.mark.parametrize("code,status", [("UNAVAILABLE", 503), ("TIMEOUT", 504), ("INVALID_JSON", 502), ("HTTP_ERROR", 502)])
def test_ollama_errors_safe_json_contract(enabled, corpus, monkeypatch, code, status):
    def fail(self, context):
        raise OllamaError(code)
    monkeypatch.setattr(dependencies.OllamaClient, "chat", fail)
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers=HEADERS)
    assert response.status_code == status
    data = response.json()
    assert data["status"] == "OLLAMA_ERROR" and data["error_code"] == code
    assert data["text"] == "" and data["cited_references"] == []
    assert "/home/" not in response.text and "127.0.0.1" not in response.text


def test_source_error_is_safe_and_not_cached(enabled, corpus, monkeypatch):
    def fail(path):
        raise OSError("/home/private SECRET internal details")
    monkeypatch.setattr(dependencies, "load_index", fail)
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers=HEADERS)
        assert response.status_code == 503 and response.json() == {"detail": "Tutor no disponible"}
        assert app.state.tutor_runtime._index is None
    assert "SECRET" not in response.text


def test_citation_warnings_not_presented_as_valid_sources(enabled, corpus, monkeypatch):
    monkeypatch.setattr(dependencies.OllamaClient, "chat", lambda self, context: OllamaGeneration(self.config.model, "text [src-fake]", False))
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers=HEADERS)
    data = response.json()
    assert data["status"] == "GENERATED_WITH_WARNINGS" and data["cited_references"] == []
    assert "UNKNOWN_CITATION:src-fake" in data["warnings"]


def test_health_not_blocked_by_sync_inference_and_concurrent_ask_rejected(enabled, corpus, monkeypatch):
    started, release = Event(), Event()
    def blocked(self, context):
        started.set()
        assert release.wait(timeout=10)
        return OllamaGeneration(self.config.model, "text", False)
    monkeypatch.setattr(dependencies.OllamaClient, "chat", blocked)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.post, PATH, json=BODY, headers=HEADERS)
        try:
            assert started.wait(timeout=5)
            assert client.get("/health").json() == {"status": "ok"}
            response = client.post(PATH, json=BODY, headers=HEADERS)
            assert response.status_code == 429 and response.headers["retry-after"] == "5"
        finally:
            release.set()
        assert future.result(timeout=5).status_code == 200


def test_no_public_cors_openapi_or_logs_of_payload(enabled, corpus, caplog):
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers={**HEADERS, "Origin": "https://outside.invalid"})
        assert "access-control-allow-origin" not in response.headers
        assert PATH not in client.get("/openapi.json").json()["paths"]
    assert TOKEN not in caplog.text and BODY["question"] not in caplog.text and "Resposta sintètica" not in caplog.text


def test_auth_gate_precedes_body_validation_and_no_store(enabled, corpus):
    with TestClient(app) as client:
        response = client.post(PATH, content="PRIVATE_MALFORMED_JSON")
        assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
        assert "PRIVATE_MALFORMED_JSON" not in response.text
        response = client.post(PATH, content="invalid", headers=HEADERS)
        assert response.status_code == 422 and response.headers["cache-control"] == "no-store"
        response = client.post(PATH, json=BODY, headers=HEADERS)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"


def test_disabled_even_with_malformed_body(corpus):
    with TestClient(app) as client:
        response = client.post(PATH, content="malformed")
    assert response.status_code == 404 and response.headers["cache-control"] == "no-store"
    assert not corpus[0] and not corpus[1]


def test_constant_time_comparison_is_used(enabled, corpus, monkeypatch):
    from secrets import compare_digest
    compared = []
    def recording(received, expected):
        compared.append((received, expected))
        return compare_digest(received, expected)
    monkeypatch.setattr(dependencies, "compare_digest", recording)
    with TestClient(app) as client:
        assert client.post(PATH, json=BODY, headers=HEADERS).status_code == 200
    assert compared and all(pair == (TOKEN.encode(), TOKEN.encode()) for pair in compared)


def test_nested_lifespan_restores_outer_runtime(enabled, corpus):
    with TestClient(app) as outer:
        assert outer.post(PATH, json=BODY, headers=HEADERS).status_code == 200
        outer_runtime = app.state.tutor_runtime
        with TestClient(app) as inner:
            assert app.state.tutor_runtime is not outer_runtime
            assert inner.post(PATH, json=BODY, headers=HEADERS).status_code == 200
        assert app.state.tutor_runtime is outer_runtime and outer_runtime._index is not None
        assert outer.post(PATH, json=BODY, headers=HEADERS).status_code == 200
    assert outer_runtime._index is None


def test_restricted_chunks_never_reach_private_tutor(enabled, corpus, monkeypatch):
    restricted = [replace(make_chunk(str(i)), relative_path="RA4/" + name)
                  for i, name in enumerate(EXCLUSIONS)]
    index = LexicalSearch(restricted)
    monkeypatch.setattr(dependencies, "load_index", lambda path: (index, None))
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY, headers=HEADERS)
    assert response.status_code == 200 and response.json()["status"] == "NO_CONTEXT"
    assert not corpus[1] and response.json()["cited_references"] == []
