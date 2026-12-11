"""Catálogo HTTP y autorización con Ollama doble; ninguna llamada real."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.api import tutor_dependencies
from app.content.ollama import OllamaClient, OllamaConfig, OllamaError
from app.core.config import get_tutor_settings
from app.main import app
from test_web_demo import (client, configured, model, password_hash, sandbox,
                           authenticated, BODY, API_TOKEN)
from test_tutor import Connection, Response

REAL_CHAT = OllamaClient.chat


@pytest.fixture
def catalog(monkeypatch):
    calls = []
    def models(self):
        calls.append(self.config)
        return ("approved:small", "qwen3.5:9b", "not-approved:large")
    monkeypatch.setattr(OllamaClient, "list_models", models)
    return calls


def approve(runtime):
    runtime.settings = replace(runtime.settings, allowed_models=("qwen3.5:9b", "approved:small"))


def test_models_require_session_and_private_guards(client, catalog):
    assert client.get("/demo/models").status_code == 401 and not catalog
    authenticated(client)
    assert client.get("/demo/models", headers={"Origin":"http://evil.invalid"}).status_code == 403
    result = client.get("/demo/models")
    assert result.status_code == 200
    assert result.json()["models"] == ["qwen3.5:9b"]
    assert result.json()["default_model"] == "qwen3.5:9b"
    assert API_TOKEN not in result.text and "127.0.0.1" not in result.text
    assert result.headers["cache-control"] == "no-store"
    client.get("/demo/models")
    assert len(catalog) == 1  # Caché de 15s, sin descubrimiento por petición GET.


def test_model_selection_per_request_and_auto_unchanged(client, catalog, monkeypatch, model):
    headers = authenticated(client)
    approve(app.state.tutor_runtime)
    seen = []
    original = OllamaClient.chat
    def record(self, context):
        seen.append(self.config)
        return original(self, context)
    monkeypatch.setattr(OllamaClient, "chat", record)
    chosen = client.post("/demo/ask", json={**BODY,"model":"approved:small"}, headers=headers)
    auto = client.post("/demo/ask", json=BODY, headers=headers)
    assert chosen.status_code == auto.status_code == 200
    assert chosen.json()["model"] == "approved:small" and auto.json()["model"] == "qwen3.5:9b"
    assert seen[0] == replace(seen[1], model="approved:small")
    assert app.state.tutor_runtime._client.config.model == "qwen3.5:9b"
    assert len(model[1]) == 1  # El índice RAG se reutiliza.


def test_unauthorized_or_uninstalled_models_never_infer(client, catalog, model):
    headers = authenticated(client)
    approve(app.state.tutor_runtime)
    for name in ["not-approved:large", "invented", "http://evil/model"]:
        assert client.post("/demo/ask", json={**BODY,"model":name}, headers=headers).status_code == 422
    assert not model[0] and not model[1]


def test_authorized_but_missing_model_rejected(client, catalog, model):
    headers = authenticated(client)
    app.state.tutor_runtime.settings = replace(app.state.tutor_runtime.settings, allowed_models=("missing",))
    assert client.post("/demo/ask", json={**BODY,"model":"missing"}, headers=headers).status_code == 422
    assert not model[0]


def test_discovery_unavailable_keeps_auto(client, monkeypatch, model):
    def unavailable(self):
        raise OllamaError("TIMEOUT")
    monkeypatch.setattr(OllamaClient, "list_models", unavailable)
    headers = authenticated(client)
    result = client.get("/demo/models").json()
    assert result["models"] == [] and result["available"] is False
    assert client.post("/demo/ask", json=BODY, headers=headers).status_code == 200
    assert client.post("/demo/ask", json={**BODY,"model":"qwen3.5:9b"}, headers=headers).status_code == 503


def test_disappeared_model_does_not_break_session(client, catalog, monkeypatch):
    headers = authenticated(client)
    approve(app.state.tutor_runtime)
    client.get("/demo/models")
    monkeypatch.setattr(OllamaClient, "list_models", lambda self: ())
    app.state.tutor_runtime._models_until = 0
    assert client.post("/demo/ask", json={**BODY,"model":"approved:small"}, headers=headers).status_code == 422
    assert client.get("/demo/session").status_code == 200


def test_private_api_selects_model_with_same_authorization(client, catalog):
    approve(app.state.tutor_runtime)
    assert client.post("/internal/tutor/ask", json={**BODY,"model":"approved:small"}).status_code == 401
    response = client.post("/internal/tutor/ask", json={**BODY,"model":"approved:small"},
                           headers={"Authorization":"Bearer " + API_TOKEN})
    assert response.status_code == 200 and response.json()["model"] == "approved:small"


def test_tags_adapter_exact_http_and_close(monkeypatch):
    connection = Connection(Response({"models":[{"name":"qwen3.5:9b"},{"name":"approved:small"}]}))
    calls = []
    def factory(host, port, *, timeout):
        calls.append((host,port,timeout))
        # El doble de chat espera body; tags no envía ninguno.
        connection.request = MagicMock()
        return connection
    monkeypatch.setattr("http.client.HTTPConnection", factory)
    assert OllamaClient(OllamaConfig(timeout=120)).list_models() == ("approved:small","qwen3.5:9b")
    assert calls == [("127.0.0.1",11435,3.0)] and connection.closed
    connection.request.assert_called_once_with("GET","/api/tags",headers={"Accept":"application/json"})


@pytest.mark.parametrize("data", [{"models":"bad"},{"models":[{"name":"<script>"}]}, [], {"models":[{}]}])
def test_invalid_tags_response_rejected(monkeypatch, data):
    connection = Connection(Response(data))
    connection.request = MagicMock()
    monkeypatch.setattr("http.client.HTTPConnection", lambda *args,**kwargs: connection)
    with pytest.raises(OllamaError):
        OllamaClient(OllamaConfig()).list_models()
    assert connection.closed


def test_allowed_model_configuration(configured, monkeypatch):
    monkeypatch.setenv("PAIMON_TUTOR_ALLOWED_MODELS","qwen3.5:9b,approved:small")
    assert get_tutor_settings().allowed_models == ("qwen3.5:9b","approved:small")
    monkeypatch.setenv("PAIMON_TUTOR_ALLOWED_MODELS","valid, bad secret")
    with pytest.raises(ValueError):
        get_tutor_settings()


def test_selection_reaches_real_http_request_config(client, monkeypatch):
    from test_tutor import generation
    requests = []
    class Http:
        def __init__(self, *args, **kwargs):
            self.model = None
        def request(self, method, path, *, headers, body=None):
            data = json.loads(body) if body else None
            requests.append((method,path,data))
            self.model = data["model"] if data else None
        def getresponse(self):
            return (Response(generation("Sintètic", model=self.model)) if self.model else
                    Response({"models":[{"name":"approved:small"}]}))
        def close(self):
            pass
    monkeypatch.setattr("http.client.HTTPConnection", Http)
    monkeypatch.setattr(OllamaClient, "chat", REAL_CHAT)
    approve(app.state.tutor_runtime)
    response = client.post("/demo/ask", json={**BODY,"model":"approved:small"}, headers=authenticated(client))
    assert response.status_code == 200 and response.json()["model"] == "approved:small"
    assert requests[0][:2] == ("GET","/api/tags")
    assert requests[1][2]["model"] == "approved:small"
    assert requests[1][2]["options"] == {"temperature":.2,"num_predict":1024}


def test_settings_view_preserves_state_and_selection_js():
    from test_chat_rendering import run, result
    output = run(mode="settings-models",result=result())
    assert output["settings"] and output["preserved"] and output["returned"]
    assert output["chosen"] == "approved:small ▾"
    posts = [r for r in output["requests"] if r["url"] == "/demo/ask"]
    assert json.loads(posts[0]["options"]["body"])["model"] == "approved:small"


def test_single_sidebar_control_js():
    from test_chat_rendering import run
    assert run(mode="sidebar-controls") == dict(openHidden=True,foldedVisible=True,openHiddenAgain=True)


@pytest.mark.parametrize("error,code", [(TimeoutError(),"TIMEOUT"), (OSError("private detail"),"UNAVAILABLE")])
def test_discovery_transport_errors_closed(monkeypatch, error, code):
    connection = Connection(Response({}))
    connection.request = MagicMock(side_effect=error)
    monkeypatch.setattr("http.client.HTTPConnection", lambda *args,**kwargs: connection)
    with pytest.raises(OllamaError) as caught:
        OllamaClient(OllamaConfig()).list_models()
    assert caught.value.code == code and "private detail" not in str(caught.value)
    assert connection.closed


def test_models_hidden_when_demo_disabled(client, catalog):
    runtime = app.state.demo_runtime
    runtime.settings = replace(runtime.settings, enabled=False)
    assert client.get("/demo/models").status_code == 404 and not catalog


def test_model_menu_keyboard_and_offline_auto():
    from test_chat_rendering import run
    output = run(mode="model-menu")
    assert output["moved"] and output["closed"] and output["restored"] and output["count"] == 2
    offline = run(mode="model-menu",catalog=dict(default_model="qwen3.5:9b",models=[],available=False,version="synthetic"))
    assert offline["count"] == 1 and "Auto continua disponible" in offline["status"]
