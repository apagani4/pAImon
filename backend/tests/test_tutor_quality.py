"""Metadatos y relevancia sintéticos; no prueban verdad semántica de un modelo."""

from dataclasses import asdict
import json
import socket

import pytest

from app.content import check_tutor
from app.content.context import TUTOR_INSTRUCTIONS
from app.content.evaluate_tutor import CASES, evaluate
from app.content.ollama import OllamaClient, OllamaConfig, OllamaError
from app.content.search import LexicalSearch
from app.content.tutor import answer_question
from app.core.config import get_tutor_settings
from test_tutor import chunk, context, generation, Response, Connection


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Red real prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def install(monkeypatch, **data):
    connection = Connection(Response(generation(**data)))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    return connection


def test_metrics_do_not_retain_content_and_detect_limit(monkeypatch):
    conn = install(monkeypatch, text="Respuesta", done_reason="length", eval_count=1024,
                   prompt_eval_count=2000, total_duration=10000, eval_duration=9000)
    result = OllamaClient(OllamaConfig()).chat(context())
    assert result.reached_limit and conn.closed
    metrics = asdict(result.metrics)
    assert metrics == dict(finish_reason="length", output_tokens=1024, input_tokens=2000,
                           total_duration_ns=10000, generation_duration_ns=9000,
                           output_characters=9, thinking_characters=0, requested_tokens=1024,
                           model="qwen3.5:9b", temperature=0.2, num_ctx=None,
                           timeout_seconds=120.0, output_budget_reached=True)
    assert "Respuesta" not in json.dumps(metrics)
    assert len(conn.requests) == 1


def test_token_counter_limit_without_length_reason(monkeypatch):
    install(monkeypatch, done_reason="stop", eval_count=64)
    assert OllamaClient(OllamaConfig(num_predict=64)).chat(context()).reached_limit


@pytest.mark.parametrize("field,value", [("eval_count", -1), ("eval_count", True),
    ("prompt_eval_count", "100"), ("total_duration", 1.2), ("eval_duration", 10**19), ("done_reason", {})])
def test_invalid_metrics_rejected(monkeypatch, field, value):
    connection = install(monkeypatch, **{field: value})
    with pytest.raises(OllamaError, match="respuesta válida") as error:
        OllamaClient(OllamaConfig()).chat(context())
    assert error.value.code == "INVALID_RESPONSE" and connection.closed


def test_thinking_only_counted_never_in_metrics(monkeypatch):
    data = generation(done_reason="stop")
    data["message"]["thinking"] = "SECRET_REASONING"
    connection = Connection(Response(data))
    monkeypatch.setattr("http.client.HTTPConnection", lambda *a, **k: connection)
    result = OllamaClient(OllamaConfig()).chat(context())
    assert result.metrics.thinking_characters == len("SECRET_REASONING")
    assert "SECRET_REASONING" not in repr(result)


@pytest.mark.parametrize("reason,warning", [("strange SECRET", "UNEXPECTED_FINISH_REASON"), ("stop", "SHORT_RESPONSE_REVIEW")])
def test_short_or_unexpected_finish_warns_without_retry(monkeypatch, reason, warning):
    connection = install(monkeypatch, text="Hola! Com a el teu tutor, t", done_reason=reason)
    result = answer_question(LexicalSearch([chunk()]), OllamaClient(OllamaConfig()), "firewall", ra="RA4", language="ca")
    assert result.status == "GENERATED_WITH_WARNINGS" and warning in result.citation_warnings
    assert len(connection.requests) == 1 and "strange SECRET" not in repr(result.generation_metrics)


@pytest.mark.parametrize("value", ["0", "8193", "unlimited", "1.5"])
def test_operator_budget_invalid_fails_closed(monkeypatch, value):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", "SyntheticOnly_Internal_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijk")
    monkeypatch.setenv("PAIMON_TUTOR_NUM_PREDICT", value)
    with pytest.raises(ValueError):
        get_tutor_settings()


def test_operator_budget_and_timeout_explicit(monkeypatch):
    monkeypatch.setenv("PAIMON_TUTOR_ENABLED", "true")
    monkeypatch.setenv("PAIMON_TUTOR_TOKEN", "SyntheticOnly_Internal_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijk")
    monkeypatch.setenv("PAIMON_TUTOR_NUM_PREDICT", "2048")
    monkeypatch.setenv("PAIMON_TUTOR_TIMEOUT", "150")
    assert get_tutor_settings().ollama.num_predict == 2048
    assert get_tutor_settings().ollama.timeout == 150
    assert OllamaConfig().num_predict == 1024


def test_question_scaffolding_does_not_create_context_or_call_model(monkeypatch):
    connection = install(monkeypatch)
    index = LexicalSearch([chunk(text="hi ha quina informació", ra="RA3"), chunk("other", "virus", ra="RA1")])
    result = answer_question(index, OllamaClient(OllamaConfig()),
                             "Quina diferència hi ha entre un virus i un cuc?", ra="RA3", language="ca")
    assert result.status == "NO_CONTEXT" and not connection.requests


def test_numbers_alone_do_not_retrieve_irrelevant_scripts():
    index = LexicalSearch([chunk(text="1 2 5 script"), chunk("topic", "RAID discos capacitat")])
    baseline = index.search("Quina capacitat RAID amb 2 discos?", course_code="IC10", module_code="0226", ra="RA4")
    focused = index.search("Quina capacitat RAID amb 2 discos?", course_code="IC10", module_code="0226", ra="RA4", focused=True)
    assert any(r.chunk_id == "a" for r in baseline)
    assert [r.chunk_id for r in focused] == ["topic"]
    assert focused == index.search("Quina capacitat RAID amb 2 discos?", course_code="IC10", module_code="0226", ra="RA4", focused=True)


def test_evaluation_is_reusable_manual_and_no_inference():
    report = evaluate(LexicalSearch([chunk(text="tallafocs firewall")]))
    assert not report["inference_performed"] and len(report["cases"]) == 11
    assert {case.ra for case in CASES} == {"RA1", "RA2", "RA3", "RA4"}
    assert {case.kind for case in CASES} >= {"definition", "comparison", "application", "calculation", "insufficient", "outside_ra"}
    assert all(row["semantic_review"] == "PENDING_MANUAL" for row in report["cases"])


def test_instructions_precise_and_not_exam_specific():
    assert "plantilla repetitiva" in TUTOR_INSTRUCTIONS and "parcialmente" in TUTOR_INSTRUCTIONS
    assert "operaciones y unidades" in TUTOR_INSTRUCTIONS
    assert all(term not in TUTOR_INSTRUCTIONS for term in ("CPD", "RAID", "virus", "tallafocs"))


def test_diagnostics_only_does_not_print_text_or_question(monkeypatch, capsys):
    install(monkeypatch, text="PRIVATE_RESPONSE", done_reason="stop", eval_count=12)
    monkeypatch.setattr(check_tutor, "load_index", lambda p: (LexicalSearch([chunk()]), type("Source", (), {"warnings": ()})()))
    assert check_tutor.main(["--source-root", ".", "--query", "firewall PRIVATE_QUESTION", "--ra", "RA4", "--language", "ca", "--diagnostics-only"]) == 0
    output = capsys.readouterr().out
    assert "PRIVATE_RESPONSE" not in output and "PRIVATE_QUESTION" not in output and "src-" not in output
    assert json.loads(output)["metrics"]["output_tokens"] == 12


def test_numeric_qualifiers_preserved_when_topic_matches():
    index = LexicalSearch([chunk(text="raid 1 discos"), chunk("five", "raid 5 discos"), chunk("unrelated", "5 script")])
    results = index.search("raid 5", course_code="IC10", module_code="0226", ra="RA4", focused=True)
    assert results[0].chunk_id == "five"
    assert all(r.chunk_id != "unrelated" for r in results)


def test_short_body_not_hidden_by_long_citation_identifier(monkeypatch):
    reference = context().references[0].citation_id
    install(monkeypatch, text="Hola [" + reference + "]", done_reason="stop")
    result = answer_question(LexicalSearch([chunk()]), OllamaClient(OllamaConfig()), "firewall", ra="RA4", language="ca")
    assert "SHORT_RESPONSE_REVIEW" in result.citation_warnings
    assert len(result.cited_references) == 1


def test_optional_missing_metrics_are_explicit_not_fabricated(monkeypatch):
    install(monkeypatch, text="Resposta")
    result = OllamaClient(OllamaConfig()).chat(context())
    assert result.metrics.finish_reason == "missing"
    assert result.metrics.output_tokens is None and result.metrics.total_duration_ns is None
    assert not result.reached_limit


def test_length_warning_preserves_text_references_without_retry(monkeypatch):
    citation = context().references[0].citation_id
    body = "Explicació parcial [" + citation + "] i encara"
    connection = install(monkeypatch, text=body, done_reason="length", eval_count=1024)
    result = answer_question(LexicalSearch([chunk()]), OllamaClient(OllamaConfig()), "firewall", ra="RA4", language="es")
    assert result.text == body and result.cited_references
    assert result.status == "GENERATED_WITH_WARNINGS" and "GENERATION_LIMIT_REACHED" in result.citation_warnings
    assert len(connection.requests) == 1
