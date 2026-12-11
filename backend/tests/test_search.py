"""Recuperación con corpus sintético; nunca usa los apuntes reales."""

from dataclasses import replace
import builtins
import socket

import pytest

from app.content.chunking import Chunk
from app.content.importer import EXCLUSIONS
from app.content.search import LexicalSearch, load_index, main, tokenize


def chunk(identifier, text, *, ra="RA1", course="IC10", module="0226", path=None):
    return Chunk(identifier, "doc-" + identifier, course, module, ra, "synthetic://source",
                 path or identifier + ".md", "hash", "Título " + identifier,
                 ("Apartado",), 0, 0, len(text), text, False)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Conexión externa prohibida")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def search(index, query, **kwargs):
    return index.search(query, course_code="IC10", module_code="0226", **kwargs)


def test_words_relevance_and_provenance():
    index = LexicalSearch([chunk("b", "còpia arxiu"), chunk("a", "còpia seguretat")])
    results = search(index, "què és una còpia de seguretat?")
    assert [item.chunk_id for item in results] == ["a", "b"]
    assert results[0].score > results[1].score > 0
    assert results[0].matched_terms == ("copia", "seguretat")
    assert results[0].heading_path == ("Apartado",)
    assert results[0].relative_path == "a.md"
    assert results[0].document_id == "doc-a"
    assert results[0].source_sha256 == "hash"
    assert results[0].source_repository == "synthetic://source"
    assert results[0].preview is None
    assert search(index, "seguretat", preview_chars=5)[0].preview == "còpia"


def test_normalization_catalan_spanish():
    assert tokenize("CÒPIA, detecció, CONTRASEÑAS, l’avaluació") == (
        "copia", "deteccio", "contrasenas", "avaluacio")
    assert len(search(LexicalSearch([chunk("a", "detecció contraseñas")]), "DETECCION", expand=False)) == 0
    assert len(search(LexicalSearch([chunk("a", "detecció contraseñas")]), "deteccio contrasenas")) == 1


@pytest.mark.parametrize("ra", ["RA1", "RA2", "RA3", "RA4"])
def test_ra_isolation_and_module_opt_in(ra):
    index = LexicalSearch([chunk(code, "seguretat", ra=code) for code in ("RA1", "RA2", "RA3", "RA4")]
                          + [chunk("intro", "seguretat", ra=None)])
    assert {result.learning_outcome_code for result in search(index, "seguretat", ra=ra)} == {ra}
    assert {result.learning_outcome_code for result in search(index, "seguretat", ra=ra, include_module=True)} == {ra, None}
    assert len(search(index, "seguretat")) == 5


def test_course_and_module_isolation():
    index = LexicalSearch([chunk("a", "seguretat"), chunk("b", "seguretat", course="OTHER"),
                          chunk("c", "seguretat", module="OTHER")])
    assert [r.chunk_id for r in search(index, "seguretat")] == ["a"]
    assert [r.chunk_id for r in index.search("seguretat", course_code="OTHER", module_code="0226")] == ["b"]


@pytest.mark.parametrize("query", ["", " \n", "què és una?", "zzzznotpresent", "?!"])
def test_empty_and_unmatched_queries(query):
    assert search(LexicalSearch([chunk("a", "còpia")]), query) == ()
    assert search(LexicalSearch([]), query) == ()


def test_deterministic_ties_and_limit():
    chunks = [chunk(str(i), "cortafuegos") for i in range(9)]
    index = LexicalSearch(reversed(chunks))
    expected = search(index, "cortafuegos", top_k=3)
    assert [r.chunk_id for r in expected] == ["0", "1", "2"]
    assert expected == search(LexicalSearch(chunks), "cortafuegos", top_k=3)
    assert expected == search(index, "cortafuegos", top_k=3)


@pytest.mark.parametrize("options", [{"top_k": 0}, {"top_k": 101}, {"preview_chars": -1},
                                      {"preview_chars": 501}, {"ra": "RA0"}])
def test_invalid_options(options):
    with pytest.raises(ValueError):
        search(LexicalSearch([]), "consulta", **options)


def test_restricted_chunks_rejected_before_tokenization():
    index = LexicalSearch([chunk("a", "secret", path="RA1/" + name) for name in EXCLUSIONS])
    assert index.chunk_count == 0
    assert search(index, "secret") == ()
    with pytest.raises(ValueError):
        LexicalSearch([chunk("a", "text"), chunk("a", "other")])


def test_real_loader_uses_existing_exclusions_no_writes(tmp_path, monkeypatch, capsys):
    (tmp_path / "RA2").mkdir()
    allowed = tmp_path / "RA2" / "Còpies.md"
    allowed.write_text("# Còpies\nUna còpia de seguretat.\n", encoding="utf-8")
    for name in EXCLUSIONS:
        (tmp_path / name).write_text("NO LEER", encoding="utf-8")
    snapshot = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in tmp_path.rglob("*.md")}
    import app.content.importer as importer
    original_read = importer._read_file
    def guarded_read(*args, **kwargs):
        assert not any(name in str(args) for name in EXCLUSIONS)
        return original_read(*args, **kwargs)
    monkeypatch.setattr(importer, "_read_file", guarded_read)
    original_open = builtins.open
    def read_only(file, mode="r", *args, **kwargs):
        assert not any(flag in mode for flag in "wax+")
        return original_open(file, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", read_only)
    index, source = load_index(tmp_path)
    assert len(source.documents) == 1
    assert len(search(index, "copia", ra="RA2")) == 1
    assert main(["--source-root", str(tmp_path), "--ra", "RA2", "--query", "copia"]) == 0
    output = capsys.readouterr().out
    assert '"preview"' not in output and "Una còpia de seguretat." not in output
    assert "Còpies.md" in output and "Resultados: 1" in output
    assert snapshot == {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in tmp_path.rglob("*.md")}


def test_cli_errors(tmp_path, capsys):
    assert main(["--source-root", str(tmp_path / "missing"), "--query", "x"]) == 2
    (tmp_path / "bad.md").write_bytes(b"\xff")
    assert main(["--source-root", str(tmp_path), "--query", "x"]) == 2
    with pytest.raises(SystemExit):
        main(["--source-root", str(tmp_path), "--query", "x", "--top-k", "0"])


def test_empty_token_corpus_and_lab_context():
    assert search(LexicalSearch([chunk("a", "!!!")]), "query") == ()
    lab = replace(chunk("lab", "laboratori"), requires_teacher_authorized_lab=True)
    assert search(LexicalSearch([lab]), "laboratori")[0].requires_teacher_authorized_lab


@pytest.mark.parametrize("query,target", [
    ("cortafuegos", "tallafocs"), ("tallafocs", "firewall"), ("firewall", "cortafuegos"),
    ("copia de seguridad", "backup"), ("còpia de seguretat", "backups"),
    ("backup", "còpies seguretat"), ("contraseña", "contrasenyes"),
    ("passwords", "contraseñas"), ("detección", "detecció"),
    ("almacenamiento", "emmagatzematge"), ("intrusiones", "intrusió"),
])
def test_explicit_vocabulary(query, target):
    index = LexicalSearch([chunk("a", target)])
    results = search(index, query)
    assert results and results[0].expanded_terms
    assert results[0].expansion_score > 0


def test_original_priority_even_against_large_expansion_score():
    index = LexicalSearch([chunk("original", "password " + "other " * 1000),
                          chunk("alias", "contrasenya contrasenyes contraseña contraseñas passwords")])
    results = search(index, "password")
    assert results[0].chunk_id == "original"
    assert results[0].original_score > 0 and results[1].original_score == 0
    assert results[1].score > results[0].score  # Prioridad lexicográfica explícita.
    assert results[0].matched_terms == ("password",)
    assert results[1].matched_terms == ()
    assert results == search(index, "password")


def test_phrase_expansion_does_not_expand_unrelated_security_word():
    from app.content.search import expand_terms
    assert not expand_terms("seguridad")
    assert not expand_terms("copia un archivo con seguridad")
    assert "backup" in expand_terms("una còpia de seguretat")
    assert expand_terms("CÒPIA DE SEGURETAT") == expand_terms("còpia de seguretat")


def test_diversity_preserves_multiple_passages_and_determinism():
    entries = [replace(chunk(str(i), "password"), document_id="same", relative_path="same.md", ordinal=i)
               for i in range(4)] + [chunk("other", "password")]
    index = LexicalSearch(entries)
    baseline = search(index, "password", expand=False, top_k=5)
    assert len(baseline) == 5
    diverse = search(index, "password", max_per_document=2, top_k=5)
    assert len(diverse) == 3
    assert sum(r.document_id == "same" for r in diverse) == 2
    assert diverse == search(LexicalSearch(reversed(entries)), "password", max_per_document=2)
    assert len(search(index, "password", max_per_document=1)) == 2
    for invalid in (-1, 101):
        with pytest.raises(ValueError):
            search(index, "password", max_per_document=invalid)


def test_expansion_obeys_all_filters_and_restrictions():
    entries = [chunk("ok", "tallafocs", ra="RA4"), chunk("other-ra", "tallafocs", ra="RA1"),
               chunk("other-course", "tallafocs", ra="RA4", course="OTHER"),
               chunk("other-module", "tallafocs", ra="RA4", module="OTHER"),
               chunk("intro", "tallafocs", ra=None)]
    entries += [chunk("restricted" + str(i), "tallafocs", ra="RA4", path="RA4/" + name)
                for i, name in enumerate(EXCLUSIONS)]
    assert [r.chunk_id for r in search(LexicalSearch(entries), "cortafuegos", ra="RA4")] == ["ok"]
    assert search(LexicalSearch(entries), "zzzzunmatched", ra="RA4") == ()


def test_cli_baseline_and_diversity(tmp_path, capsys):
    (tmp_path / "RA4").mkdir()
    (tmp_path / "RA4" / "Tema.md").write_text("# Tallafocs\nfirewall", encoding="utf-8")
    args = ["--source-root", str(tmp_path), "--ra", "RA4", "--query", "cortafuegos"]
    assert main(args + ["--no-expansion"]) == 0
    assert "Resultados: 0" in capsys.readouterr().out
    assert main(args + ["--max-per-document", "2"]) == 0
    assert "Resultados: 0" not in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(args + ["--max-per-document", "-1"])


def test_evaluation_compares_baseline_expansion_and_diversity(tmp_path, capsys):
    from app.content.evaluate_search import EvaluationCase, evaluate, main as evaluate_main
    index = LexicalSearch([chunk("a", "tallafocs", ra="RA4")])
    cases = (EvaluationCase("synthetic", "RA4", "cortafuegos", ("a.md",)),)
    report = evaluate(index, cases)
    assert report["hits"] == {"original": 0, "expanded": 1, "expanded_diverse": 1}
    assert report["cases"][0]["hit_delta"] == 1
    assert report == evaluate(index, cases)
    assert "preview" not in report["cases"][0]["expanded"]["results"][0]
    assert evaluate_main(["--source-root", str(tmp_path / "missing")]) == 2
    (tmp_path / "Intro.md").write_text("# Sintètic\ntext", encoding="utf-8")
    assert evaluate_main(["--source-root", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert '"expected_documents_missing"' in output and "# Sintètic" not in output


@pytest.mark.parametrize("query,target", [
    ("confidencialidad", "confidencialitat"),
    ("confidencialitat", "confidencialidad"),
])
def test_confidentiality_alias_preserves_provenance_priority_and_determinism(query, target):
    translated = chunk("translated", target)
    original = chunk("original", query + " filler" * 1000)
    entries = [translated, original]
    index = LexicalSearch(entries)
    results = search(index, query, ra="RA1")
    assert [r.chunk_id for r in results] == [original.id, translated.id]
    expanded = results[1]
    assert expanded.matched_terms == () and expanded.expanded_terms == (target,)
    assert expanded.original_score == 0 and expanded.expansion_score > 0
    for field in ("document_id", "relative_path", "source_repository", "source_sha256",
                  "document_title", "heading_path", "learning_outcome_code"):
        assert getattr(expanded, field) == getattr(translated, field)
    assert index.get_chunk(expanded.chunk_id) == translated
    assert results == search(index, query, ra="RA1")
    assert results == search(LexicalSearch(reversed(entries)), query, ra="RA1")
    assert search(LexicalSearch([translated]), query, ra="RA1", expand=False) == ()
    assert [r.chunk_id for r in search(index, query, ra="RA1", expand=False)] == [original.id]


@pytest.mark.parametrize("query,target", [
    ("confidencialidad", "confidencialitat"),
    ("confidencialitat", "confidencialidad"),
])
def test_confidentiality_alias_respects_scope_and_empty_results(query, target):
    allowed = chunk("allowed", target)
    excluded = [chunk("other-ra", target, ra="RA2"),
                chunk("other-course", target, course="OTHER"),
                chunk("other-module", target, module="OTHER"),
                chunk("intro", target, ra=None)]
    index = LexicalSearch([allowed, *excluded])
    assert [r.chunk_id for r in search(index, query, ra="RA1")] == [allowed.id]
    assert search(LexicalSearch(excluded), query, ra="RA1") == ()
    assert search(index, "zzzzunmatched", ra="RA1") == ()
    assert search(index, query + "zzzz", ra="RA1") == ()  # No substring expansion.
