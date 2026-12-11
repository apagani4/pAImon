"""Paridad de herramientas y diagnóstico sin cambiar políticas de cobertura."""

import json
import socket
from types import SimpleNamespace

import pytest

from app.content import check_context
from app.content.context import build_context
from app.content.importer import EXCLUSIONS
from app.content.ollama import OllamaConfig, OllamaGeneration
from app.content.search import LexicalSearch
from app.content.tutor import answer_question, prepare_tutor_context
from test_tutor import chunk


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Red real prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def index():
    chunks = [chunk(str(i), "Comparar alternatives recuperació " + str(i), document_id="one",
                    relative_path="one.md", ordinal=i, heading_path=("Alternatives", str(i))) for i in range(6)]
    chunks += [chunk("other" + str(i), "comparar recuperació document independent " + str(i), ordinal=i) for i in range(4)]
    return LexicalSearch(chunks)


@pytest.mark.parametrize("question", ["Comparar alternatives de recuperació", "recuperació 1", "documents recuperació", "zzznothing"])
def test_checker_matches_orchestrator_for_comparative_simple_multi_and_empty(monkeypatch, capsys, question):
    source = index()
    captured = []
    class Client:
        config = OllamaConfig()
        def chat(self, context):
            captured.append(context)
            return OllamaGeneration(self.config.model, "Synthetic response", False)
    result = answer_question(source, Client(), question, ra="RA4", language="ca")
    monkeypatch.setattr(check_context, "load_index", lambda p: (source, SimpleNamespace(warnings=())))
    assert check_context.main(["--source-root", ".", "--query", question, "--ra", "RA4", "--language", "ca", "--diagnostics"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [r["chunk_id"] for r in report["sources"]] == list(result.chunk_ids)
    assert report["context_characters"] == result.context_characters
    assert report["status"] == ("READY" if captured else "NO_CONTEXT")
    assert all("text" not in row and "preview" not in row for row in report["candidates"])


def test_trace_quota_and_fragment_limit_without_changing_selection():
    source, rows = index(), []
    _, traced = prepare_tutor_context(source, "comparar recuperació", course_code="IC10", module_code="0226", ra="RA4", language="ca", diagnostics=rows)
    _, plain = prepare_tutor_context(source, "comparar recuperació", course_code="IC10", module_code="0226", ra="RA4", language="ca")
    assert traced == plain and len(plain.passages) == 5
    assert {r["reason"] for r in rows} >= {"SELECTED", "DOCUMENT_QUOTA", "FRAGMENT_LIMIT"}
    assert [r["position"] for r in rows] == list(range(1, len(rows) + 1))
    assert sum(r["selected"] for r in rows) == 5


def test_budget_reason_and_fallback_to_smaller_chunk():
    source = LexicalSearch([chunk("big", "recuperació " * 1000), chunk("small", "recuperació")])
    rows = []
    _, context = prepare_tutor_context(source, "recuperació", course_code="IC10", module_code="0226", ra="RA4", language="ca", max_chars=4500, diagnostics=rows)
    assert context.character_count <= 4500
    assert any(r["reason"] == "CHARACTER_BUDGET" for r in rows)
    assert {p.chunk_id for p in context.passages} == {"small"}


def test_trace_preserves_exclusions_ra_and_multi_document_context():
    source = LexicalSearch([chunk("yes", "recuperació primer"), chunk("two", "recuperació segon"),
                           chunk("outside", "recuperació", ra="RA3"),
                           *[chunk("excluded" + str(i), "recuperació", relative_path=name) for i, name in enumerate(EXCLUSIONS)]])
    rows = []
    _, context = prepare_tutor_context(source, "recuperació", course_code="IC10", module_code="0226", ra="RA4", language="ca", diagnostics=rows)
    assert {p.chunk_id for p in context.passages} == {"yes", "two"}
    assert {r["chunk_id"] for r in rows} == {"yes", "two"}
    assert all(p.learning_outcome_code == "RA4" for p in context.passages)


def test_empty_trace_has_no_false_coverage():
    rows = []
    _, context = prepare_tutor_context(index(), "unmatchedxyz", course_code="IC10", module_code="0226", ra="RA4", language="ca", diagnostics=rows)
    assert context.status == "NO_CONTEXT" and rows == []
