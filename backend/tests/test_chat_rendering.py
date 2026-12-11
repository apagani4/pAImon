"""JS real sobre DOM sintético: no acredita compatibilidad visual del navegador."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

JS = Path(__file__).parents[1] / "app/web/static/app.js"
HARNESS = Path(__file__).with_name("web_demo_harness.cjs")


def run(**options):
    node = shutil.which("node")
    if not node:
        pytest.skip("JS runtime local no disponible; no se instala infraestructura")
    process = subprocess.run([node, str(HARNESS)], input=json.dumps({"path": str(JS), **options}),
                             capture_output=True, text=True, timeout=5, check=True)
    return json.loads(process.stdout)


def nodes(tree):
    yield tree
    for child in tree.get("children", []):
        yield from nodes(child)


def text(tree):
    return tree.get("_text", "") + "".join(text(child) for child in tree.get("children", []))


def result(**changes):
    return {"status": "GENERATED", "text": "**Resposta** clara.", "ra": "RA4", "language": "ca",
            "cited_references": [], "warnings": [], **changes}


@pytest.mark.parametrize("source,tag", [("# Títol", "H3"), ("**fort**", "STRONG"), ("*èmfasi*", "EM"),
    ("__fort__", "STRONG"), ("_èmfasi_", "EM"), ("`codi`", "CODE"), ("- un\n- dos", "UL"),
    ("1. un\n2. dos", "OL"), ("```python\nx = 1\n```", "PRE"), ("paràgraf\n\nsegon", "P")])
def test_supported_markdown_executes_actual_renderer(source, tag):
    tree = run(mode="markdown", text=source)
    assert tag in {n["tagName"] for n in nodes(tree)}


@pytest.mark.parametrize("source", ['<script>alert(1)</script>', '<img src=x onerror="alert(1)">',
    '[clic](javascript:alert(1))', '![imatge](https://invalid.test/image)', '<svg onload=alert(1)>',
    '```html\n<script>alert(1)</script>\n```', '[x](data:text/html,<script>alert(1)</script>)'])
def test_untrusted_html_links_images_never_create_active_nodes(source):
    tree = run(mode="markdown", text=source)
    assert all(n["tagName"] in {"DIV", "P", "PRE", "CODE", "#TEXT"} for n in nodes(tree))
    assert all(not n["attributes"] for n in nodes(tree))
    assert source.replace('```html\n', '').replace('\n```', '') in text(tree)


def test_unclosed_fence_remains_code_without_execution():
    tree = run(mode="markdown", text='~~~\n<img onerror=alert(1)>\n')
    assert "PRE" in {n["tagName"] for n in nodes(tree)}
    assert '<img onerror=alert(1)>' in text(tree)


@pytest.mark.parametrize("shift,composing,expected", [(False, False, True), (True, False, False), (False, True, False)])
def test_enter_shift_enter_and_ime(shift, composing, expected):
    assert run(mode="keyboard", shift=shift, composing=composing) == {"prevented": expected, "submitted": expected}


@pytest.mark.parametrize("warning,expected", [("GENERATION_LIMIT_REACHED", "límit de generació"),
    ("SHORT_RESPONSE_REVIEW", "molt breu"), ("UNEXPECTED_FINISH_REASON", "inesperada"),
    ("NO_VALID_CITATIONS", "referències")])
def test_warning_specificity_and_copy(warning, expected):
    data = result(status="GENERATED_WITH_WARNINGS", warnings=[warning])
    output = run(mode="answer", result=data)
    assert expected in text(output["tree"])
    assert output["copies"] == [data["text"]]
    assert all(r["url"] in {"/demo/session", "/demo/config"} for r in output["requests"])


@pytest.mark.parametrize("scroll,expected", [(0, 0), (850, 1000)])
def test_response_scroll_preserves_reader_position(scroll, expected):
    output = run(mode="answer", result=result(), scrollTop=scroll)
    assert output["scrollTop"] == expected


def test_sources_show_filename_and_original_title_without_fabricated_links():
    ref = dict(citation_id="src-" + "a" * 64, document_title="Llicència", relative_path="RA3/Monitoratge.md", learning_outcome_code="RA3")
    output = run(mode="answer", result=result(ra="RA3", cited_references=[ref], text="Fet [" + ref["citation_id"] + "]"))
    body = text(output["tree"])
    assert "Monitoratge" in body and "Títol original: Llicència" in body
    assert "[font 1]" in body
    assert all(n["tagName"] != "A" for n in nodes(output["tree"]))


def test_no_context_not_rendered_as_generated_fact():
    output = run(mode="answer", result=result(status="NO_CONTEXT", text=""))
    assert "No he trobat prou context" in text(output["tree"])
    assert not output["copies"]
