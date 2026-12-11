"""Regresiones sintéticas de expansión y diagnósticos sin corpus ni red real."""
import builtins
from dataclasses import asdict
import json
import socket

import pytest

from app.content.importer import EXCLUSIONS
from app.content.search import LexicalSearch, expand_terms, query_terms
from app.content.ollama import OllamaClient, OllamaConfig
from app.content.tutor import answer_question
from app.api.tutor_schemas import TutorAskResponse
from test_tutor import chunk, context, generation, Response, Connection


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Red real prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


@pytest.mark.parametrize("query", [
    "copia de seguridad completa incremental diferencial ejemplo empresa",
    "còpia de seguretat completa incremental diferencial exemple empresa",
    "Explica las copias de seguridad con un ejemplo y un máximo de 150 palabras",
    "Explica les còpies de seguretat amb un exemple i un màxim de 150 paraules",
])
@pytest.mark.parametrize("focused", [False, True])
def test_compound_expansion_before_sorting(query, focused):
    # Reproduce el recorrido anterior: ordenar intercala otras palabras en el alias.
    old_expansion = expand_terms(" ".join(sorted(set(query_terms(query, focused=focused)))))
    assert "backup" not in old_expansion
    entries = [chunk("allowed", "backup", ra="RA2"),
               chunk("other_ra", "backup", ra="RA4"),
               chunk("other_course", "backup", ra="RA2", course_code="OTHER"),
               chunk("other_module", "backup", ra="RA2", module_code="OTHER")]
    entries += [chunk("excluded" + str(i), "backup", ra="RA2", relative_path="RA2/" + name)
                for i, name in enumerate(EXCLUSIONS)]
    index = LexicalSearch(entries)
    results = index.search(query, course_code="IC10", module_code="0226", ra="RA2", focused=focused)
    assert [r.chunk_id for r in results] == ["allowed"]
    assert results[0].expanded_terms == ("backup",)
    assert index.search(query, course_code="IC10", module_code="0226", ra="RA2",
                        focused=focused, expand=False) == ()
    assert results == index.search(query, course_code="IC10", module_code="0226", ra="RA2", focused=focused)


def test_simple_expansion_scores_order_and_duplicates_preserved():
    index = LexicalSearch([chunk("literal", "cortafuegos"), chunk("alias", "firewall")])
    options = dict(course_code="IC10", module_code="0226", ra="RA4")
    baseline = index.search("cortafuegos", **options)
    assert [r.chunk_id for r in baseline] == ["literal", "alias"]
    assert baseline == index.search("cortafuegos cortafuegos", **options)
    assert baseline[0].original_score > 0 and baseline[0].expansion_score == 0
    assert baseline[1].original_score == 0 and baseline[1].expansion_score > 0
    assert len(expand_terms("copia de seguridad copia de seguridad")) == len(set(expand_terms("copia de seguridad")))


@pytest.mark.parametrize("reason,tokens,expected", [
    ("stop", 12, False), ("length", 1024, True), ("length", 102, False),
    ("stop", 1024, True), (None, None, None),
])
def test_diagnostics_match_sent_options_and_preserve_warnings(monkeypatch, caplog, reason, tokens, expected):
    ref = context().references[0].citation_id
    body = "PRIVATE_RESPONSE " + "explicación sintética " * 5 + "[" + ref + "]"
    data = generation(text=body)
    if reason is not None:
        data.update(done_reason=reason, eval_count=tokens, prompt_eval_count=3994,
                    eval_duration=123, total_duration=456)
    data["message"]["thinking"] = "PRIVATE_THINKING"
    connection = Connection(Response(data))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    config = OllamaConfig(num_ctx=8192)
    result = answer_question(LexicalSearch([chunk()]), OllamaClient(config),
                             "firewall PRIVATE_QUESTION", ra="RA4", language="ca")
    metrics = asdict(result.generation_metrics)
    payload = connection.requests[0][2]
    assert metrics["model"] == payload["model"]
    assert metrics["temperature"] == payload["options"]["temperature"]
    assert metrics["num_ctx"] == payload["options"]["num_ctx"] == 8192
    assert metrics["requested_tokens"] == payload["options"]["num_predict"] == 1024
    assert metrics["timeout_seconds"] == 120.0
    assert metrics["output_budget_reached"] is expected
    assert metrics["finish_reason"] == (reason or "missing")
    assert metrics["generation_duration_ns"] == (123 if reason else None)
    assert metrics["input_tokens"] == (3994 if reason else None)
    assert ("GENERATION_LIMIT_REACHED" in result.citation_warnings) == (reason == "length" or expected is True)
    assert result.text == body and result.cited_references
    assert connection.closed and len(connection.requests) == 1
    diagnostic = json.dumps(metrics)
    assert all(secret not in diagnostic + caplog.text for secret in
               ("PRIVATE_QUESTION", "PRIVATE_RESPONSE", "PRIVATE_THINKING", "test-sha", "synthetic://", "127.0.0.1"))
    # El contrato público sigue sin incluir observabilidad interna.
    assert not {"generation_metrics", "num_ctx", "requested_tokens", "output_budget_reached"} & set(TutorAskResponse.model_fields)


@pytest.mark.parametrize("error,code", [(TimeoutError("PRIVATE_TRANSPORT"), "TIMEOUT"),
                                       (OSError("PRIVATE_TRANSPORT"), "UNAVAILABLE")])
def test_transport_error_no_content_logs_or_retry(monkeypatch, caplog, error, code):
    connection = Connection(Response(generation()), error=error)
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    result = answer_question(LexicalSearch([chunk()]), OllamaClient(OllamaConfig()),
                             "firewall PRIVATE_QUESTION", ra="RA4", language="es")
    assert result.status == "OLLAMA_ERROR" and result.error_code == code
    assert result.generation_metrics is None
    assert result.text == "" and connection.closed and len(connection.requests) == 1
    assert "PRIVATE_TRANSPORT" not in repr(result) + caplog.text


def test_metrics_no_file_writes_and_no_default_change(monkeypatch):
    prepared = context()
    connection = Connection(Response(generation(done_reason="stop")))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    def forbidden(*args, **kwargs):
        raise AssertionError("Acceso a archivos no permitido durante la generación")
    monkeypatch.setattr(builtins, "open", forbidden)
    output = OllamaClient(OllamaConfig()).chat(prepared)
    assert output.metrics.num_ctx is None and output.metrics.output_budget_reached is None
    assert connection.requests[0][2]["options"] == {"temperature": 0.2, "num_predict": 1024}
    assert connection.requests[0][2]["think"] is False


def test_selected_model_and_nondefault_options_are_per_request(monkeypatch):
    config = OllamaConfig(model="synthetic-model:small", temperature=0.4,
                          num_predict=2048, num_ctx=8192, timeout=150)
    connection = Connection(Response(generation(model=config.model, done_reason="stop", eval_count=20)))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    output = OllamaClient(config).chat(context())
    assert output.metrics.model == "synthetic-model:small"
    assert output.metrics.temperature == 0.4
    assert output.metrics.requested_tokens == 2048 and output.metrics.timeout_seconds == 150
    assert output.metrics.num_ctx == 8192 and output.metrics.output_budget_reached is False
    assert OllamaConfig().model == "qwen3.5:9b" and OllamaConfig().num_ctx is None
