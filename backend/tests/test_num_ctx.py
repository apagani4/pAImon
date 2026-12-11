"""Ventana explícita con transporte sintético; ninguna conexión a CASA."""

import socket
from types import SimpleNamespace

import pytest

from app.content import check_tutor
from app.content.ollama import OllamaClient, OllamaConfig, prepare_request
from app.content.search import LexicalSearch
from app.core.config import get_tutor_settings
from test_tutor import chunk, context, Connection, Response, generation


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Red real prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.delenv("PAIMON_TUTOR_NUM_CTX", raising=False)


def test_default_and_old_positional_constructor_unchanged():
    config = OllamaConfig("http://127.0.0.1:11435", "qwen3.5:9b", .1, 512, 60)
    assert config.num_ctx is None and config.timeout == 60
    assert prepare_request(context(), config)["options"] == {"temperature": .1, "num_predict": 512}


@pytest.mark.parametrize("value", [True, False, 0, -1, 32769, 8192.0, "8192", float("nan")])
def test_invalid_num_ctx(value):
    with pytest.raises(ValueError):
        OllamaConfig(num_ctx=value)


@pytest.mark.parametrize("value", [1, 8192, 32768])
def test_bounded_explicit_context(value):
    request = prepare_request(context(), OllamaConfig(num_ctx=value))
    assert request["options"] == {"temperature": .2, "num_predict": 1024, "num_ctx": value}
    assert request["stream"] is False and request["think"] is False
    assert [m["role"] for m in request["messages"]] == ["system", "user"]


@pytest.mark.parametrize("explicit", [False, True])
def test_cli_reaches_serialized_http_body(monkeypatch, capsys, explicit):
    connection = Connection(Response(generation(done_reason="stop")))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    monkeypatch.setattr(check_tutor, "load_index", lambda root: (LexicalSearch([chunk()]), SimpleNamespace(warnings=())))
    args = ["--source-root", ".", "--ra", "RA4", "--language", "ca", "--query", "firewall", "--diagnostics-only"]
    if explicit:
        args += ["--num-ctx", "8192"]
    assert check_tutor.main(args) == 0
    request = connection.requests[0][2]
    assert (request["options"].get("num_ctx") == 8192) if explicit else ("num_ctx" not in request["options"])
    assert connection.closed and len(connection.requests) == 1
    capsys.readouterr()


def enable(monkeypatch):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", "SyntheticOnly_Internal_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijk")


def test_backend_optional_and_explicit_environment(monkeypatch):
    enable(monkeypatch)
    assert get_tutor_settings().ollama.num_ctx is None
    monkeypatch.setenv("PAIMON_TUTOR_NUM_CTX", "8192")
    config = get_tutor_settings().ollama
    assert prepare_request(context(), config)["options"]["num_ctx"] == 8192
    assert config.num_predict == 1024 and config.timeout == 120 and config.temperature == .2


@pytest.mark.parametrize("value", ["", "true", "0", "-1", "32769", "8192.5"])
def test_backend_invalid_environment(monkeypatch, value):
    enable(monkeypatch)
    monkeypatch.setenv("PAIMON_TUTOR_NUM_CTX", value)
    with pytest.raises(ValueError, match="Configuración del tutor privado incompatible"):
        get_tutor_settings()


def test_invalid_cli_does_not_load_source_or_connect(monkeypatch, capsys):
    monkeypatch.setattr(check_tutor, "load_index", lambda p: pytest.fail("No leer fuente con configuración inválida"))
    assert check_tutor.main(["--source-root", ".", "--ra", "RA3", "--language", "ca", "--query", "test", "--num-ctx", "0"]) == 2
    capsys.readouterr()


def test_explicit_context_does_not_allow_external_destination():
    with pytest.raises(ValueError):
        OllamaConfig(url="http://example.invalid:11434", num_ctx=8192)
