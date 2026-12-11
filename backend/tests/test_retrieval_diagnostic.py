"""Regresión estructural sintética: ramas con tema heredado, sin inferencia real."""

from collections import Counter
from dataclasses import replace
import hashlib
import json
import socket

import pytest

from app.content.chunking import chunk_document
from app.content.importer import Document, stable_id
from app.content.markdown import parse_markdown
from app.content.context import build_context
from app.content.ollama import OllamaClient, OllamaConfig, OllamaGeneration, prepare_request
from app.content.search import LexicalSearch
from app.content.tutor import answer_question, prepare_tutor_context, validate_citations
from test_tutor import chunk


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Inferencia/red real prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def corpus():
    common = dict(document_id="procedure", relative_path="RA4/procedure.md", document_title="Procediment")
    return [
        chunk("intro", "recuperar servei: dos camins", ordinal=0, heading_path=("Recuperar servei",), **common),
        chunk("one", "recuperar servei amb una primera opció", ordinal=1,
              heading_path=("Recuperar servei", "Opció A"), **common),
        chunk("two", "Segona opció: conservar les proves i consultar l'especialista.", ordinal=2,
              heading_path=("Recuperar servei", "Opció B"), **common),
        chunk("other", "recuperar observació i registres", heading_path=("Monitoratge",)),
    ]


def test_body_only_search_misses_branch_and_parent_heading_recovers_it():
    index = LexicalSearch(corpus())
    args = dict(course_code="IC10", module_code="0226", ra="RA4", focused=True, top_k=100)
    before = index.search("recuperar servei", max_per_document=2, **args)
    after = index.search("recuperar servei", max_per_document=3, heading_weight=.5, **args)
    assert "two" not in {r.chunk_id for r in before}
    assert "two" in {r.chunk_id for r in after}
    assert after == index.search("recuperar servei", max_per_document=3, heading_weight=.5, **args)
    assert index.get_chunk("two").text == corpus()[2].text  # Sin reescribir el fragmento.


def test_orchestrator_passes_complete_branches_in_order_and_reference_ids():
    index = LexicalSearch(corpus())
    captured = []
    class Client:
        config = OllamaConfig()
        def chat(self, context):
            request = prepare_request(context, self.config)
            captured.append((context, request))
            return OllamaGeneration(self.config.model, "Resposta sense cites", False)
    result = answer_question(index, Client(), "recuperar servei", ra="RA4", language="ca")
    context, request = captured[0]
    user = json.loads(request["messages"][1]["content"])
    assert {p.chunk_id for p in context.passages} >= {"intro", "one", "two"}
    assert [p.chunk_id for p in context.passages][:3] == ["intro", "one", "two"]
    assert [p["text"] for p in user["passages"]] == [p.text for p in context.passages]
    assert all(p["text"] == index.get_chunk(p["chunk_id"]).text for p in user["passages"])
    assert {p["citation_id"] for p in user["passages"]} <= {r["citation_id"] for r in user["references"]}
    assert len(context.passages) <= 5 and context.character_count <= 16000
    assert result.status == "GENERATED_WITH_WARNINGS" and "NO_VALID_CITATIONS" in result.citation_warnings
    assert not result.cited_references  # No se fabrican citas aunque existan referencias.
    assert "proves" not in request["messages"][0]["content"]


def test_full_reference_ids_are_accepted_partial_or_title_only_are_not():
    index = LexicalSearch(corpus())
    context = build_context("recuperar servei", course_code="IC10", module_code="0226", ra="RA4", language="ca",
                            results=index.search("recuperar servei", course_code="IC10", module_code="0226", ra="RA4"),
                            resolve_chunk=index.get_chunk)
    reference = context.references[0]
    cited, warnings = validate_citations("Explicació [" + reference.citation_id + "]", context.references)
    assert cited == (reference,) and not warnings
    for response in ("Font: Procediment", "[src-abc]", "[1]"):
        cited, warnings = validate_citations(response, context.references)
        assert not cited and "NO_VALID_CITATIONS" in warnings


def test_heading_search_respects_ra_and_does_not_create_new_ids():
    chunks = corpus()
    index = LexicalSearch(chunks + [replace(chunks[2], id="outside", learning_outcome_code="RA3"),
                                   replace(chunks[2], id="module", learning_outcome_code=None)])
    results = index.search("recuperar servei", course_code="IC10", module_code="0226", ra="RA4", heading_weight=.5, top_k=100)
    assert all(r.learning_outcome_code == "RA4" for r in results)
    assert {r.chunk_id for r in results} <= {c.id for c in chunks}
    assert "two" in {r.chunk_id for r in results}


@pytest.mark.parametrize("weight", [-.1, 1.1, float("nan"), float("inf")])
def test_heading_weight_is_bounded(weight):
    with pytest.raises(ValueError):
        LexicalSearch(corpus()).search("servei", course_code="IC10", module_code="0226", heading_weight=weight)


@pytest.mark.parametrize("query,target,language", [
    ("confidencialidad", "confidencialitat", "es"),
    ("confidencialitat", "confidencialidad", "ca"),
])
def test_confidentiality_markdown_to_context_is_scoped_and_bounded(monkeypatch, query, target, language):
    def forbidden_generation(*args, **kwargs):
        raise AssertionError("Context preparation must not call generation")
    monkeypatch.setattr(OllamaClient, "chat", forbidden_generation)

    chunks = []
    for document_name in ("first", "second"):
        # Invented Markdown only, distinct sections prevent exact-text deduplication.
        text = "".join(f"## Synthetic {document_name} {i}\n{target} synthetic {document_name} {i}.\n"
                       for i in range(8))
        parsed = parse_markdown(text, "Synthetic")
        path = f"RA1/{document_name}.md"
        document = Document(stable_id("synthetic://aliases", path), "IC10", "0226", "RA1",
                            parsed.title, path, hashlib.sha256(text.encode()).hexdigest(),
                            "synthetic://aliases", parsed.text, parsed.headings, (), (), False)
        chunks.extend(chunk_document(document))
    excluded = [replace(chunks[0], id="outside-ra", learning_outcome_code="RA2"),
                replace(chunks[0], id="outside-course", course_code="OTHER"),
                replace(chunks[0], id="outside-module", module_code="OTHER")]
    index = LexicalSearch([*chunks, *excluded])
    options = dict(course_code="IC10", module_code="0226", ra="RA1", language=language)
    results, context = prepare_tutor_context(index, query, **options)
    assert context.status == "READY"  # Selected documents, not semantic sufficiency.
    assert len(context.passages) == 5 and context.character_count <= 16000
    assert max(Counter(p.document_id for p in context.passages).values()) <= 3
    assert {r.chunk_id for r in results} <= {c.id for c in chunks}
    assert all(r.original_score == 0 and r.expanded_terms == (target,) for r in results)
    assert {r.citation_id for r in context.references} == {p.citation_id for p in context.passages}
    assert {r.document_id for r in context.references} == {p.document_id for p in context.passages}
    references = {r.citation_id: r for r in context.references}
    for passage in context.passages:
        canonical = index.get_chunk(passage.chunk_id)
        reference = references[passage.citation_id]
        assert canonical in chunks and passage.text == canonical.text
        assert passage.citation_id == "src-" + stable_id(canonical.source_repository,
                                                       canonical.document_id, canonical.source_sha256)
        assert reference.relative_path == canonical.relative_path
        assert reference.source_sha256 == canonical.source_sha256
        assert reference.source_repository == canonical.source_repository
    assert context == prepare_tutor_context(index, query, **options)[1]
    for empty_index, question in ((LexicalSearch(excluded), query), (index, "zzzzunmatched")):
        _, empty = prepare_tutor_context(empty_index, question, **options)
        assert empty.status == "NO_CONTEXT" and not empty.passages and not empty.references
