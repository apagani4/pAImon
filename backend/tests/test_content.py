"""Preparación Markdown con fixtures sintéticos; sin corpus real ni servicios."""

from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import socket

import pytest

from app.content.chunking import chunk_document
from app.content import importer
from app.content.check_import import main, metadata_inventory, prepare_summary
from app.content.importer import EXCLUSIONS, detect_ra, import_source
from app.content.markdown import parse_markdown


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("El procesador no puede usar la red")
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("ra", ["RA1", "RA2", "RA3", "RA4"])
def test_ra_from_directory_and_module_separation(tmp_path, ra):
    write(tmp_path, f"{ra}/Àmbit amb espais.md", "# Títol\nText.")
    write(tmp_path, "Introducció RA1.md", "# Mòdul\nNo és una unitat.")
    result = import_source(tmp_path)
    ra_doc = next(doc for doc in result.documents if doc.relative_path.startswith(ra + "/"))
    intro = next(doc for doc in result.documents if doc.relative_path == "Introducció RA1.md")
    assert ra_doc.learning_outcome_code == ra
    assert intro.learning_outcome_code is None
    assert ra_doc.course_code == intro.course_code == "IC10"
    assert ra_doc.module_code == "0226"
    assert "learning_unit_id" not in asdict(ra_doc)
    assert detect_ra("RA1/RA2/ambiguous.md") is None


def test_markdown_frontmatter_headings_lists_fences_and_utf8(tmp_path):
    text = '''---
title: "Títol explícit"
publish: true
---
# Apartat
Paràgraf amb àccents.

- Primer
- Segon

## Codi
```python
# No és un encapçalament
print("![falsa](image.png)")
```
'''
    write(tmp_path, "RA1/Àccents i espais.md", text)
    doc, = import_source(tmp_path).documents
    assert doc.title == "Títol explícit"
    assert [(h.level, h.title, h.line) for h in doc.headings] == [(1, "Apartat", 5), (2, "Codi", 11)]
    assert doc.headings[-1].path == ("Apartat", "Codi")
    assert "- Primer\n- Segon" in doc.text
    assert 'print("![falsa](image.png)")' in doc.text
    assert not doc.resources
    assert doc.sha256 == hashlib.sha256(text.encode()).hexdigest()


def test_setext_headings_and_tilde_fence():
    parsed = parse_markdown("Title\n=====\n\n~~~\n## not heading\n~~~\n\nSub\n---\n", "fallback")
    assert [heading.title for heading in parsed.headings] == ["Title", "Sub"]
    assert "## not heading" in parsed.text


def test_empty_and_bom(tmp_path):
    write(tmp_path, "empty.md", "")
    write(tmp_path, "bom.md", "\ufeff# Títol\n")
    result = import_source(tmp_path)
    empty = next(doc for doc in result.documents if doc.relative_path == "empty.md")
    assert empty.title == "empty"
    assert chunk_document(empty) == ()
    assert any(w.code == "empty_document" for w in result.warnings)
    assert next(doc for doc in result.documents if doc.relative_path == "bom.md").title == "Títol"


def test_resources_markdown_wiki_reference_style_html_and_code(tmp_path):
    write(tmp_path, "RA1/target.md", "# Target")
    # Solo nombres de adjuntos: el importador no abre sus bytes.
    image = tmp_path / "RA1/image.png"
    image.write_bytes(b"not-an-image")
    write(tmp_path, "RA1/note.md", '''# Links
[regular](target.md#section)
![image](image.png)
[[target| Target]]
![[image.png]]
![reference][img]
[img]: image.png
<a href="target.md">link</a><img src="image.png">
`![ignored](missing.png)`
![unknown][undefined]
[escape](../../secret.md)
[file](file:///private/file.png)
[remote](https://example.invalid/never-fetch)
[JS](javascript:alert(1))
''')
    doc = next(doc for doc in import_source(tmp_path).documents if doc.relative_path == "RA1/note.md")
    assert sum(ref.kind == "image" for ref in doc.resources) == 5
    assert not any(ref.target == "missing.png" for ref in doc.resources)
    statuses = {ref.target: ref.status for ref in doc.resources}
    assert statuses["target.md#section"] == "local_exists"
    assert statuses["target"] == "local_exists"
    assert statuses["undefined"] == "undefined_reference"
    assert statuses["../../secret.md"] == statuses["file:///private/file.png"] == "outside_source"
    assert statuses["https://example.invalid/never-fetch"] == "external_unchecked"
    assert statuses["javascript:alert(1)"] == "scheme_unchecked"


def test_nested_image_link_and_paths_with_parentheses():
    parsed = parse_markdown('[![alt](pic(1).png)](https://example.invalid)\n', "title")
    assert {(r.kind, r.target) for r in parsed.references} == {
        ("image", "pic(1).png"), ("resource", "https://example.invalid"),
    }


def test_relative_resources_and_ambiguous_wiki_links(tmp_path):
    write(tmp_path, "RA1/note.md", "[good](../asset.pdf)\n[missing](missing.pdf)\n[[same]]\n[bad](%2e%2e/%2e%2e/secret.md)")
    (tmp_path / "asset.pdf").write_bytes(b"attachment-not-read")
    write(tmp_path, "RA2/same.md", "text")
    write(tmp_path, "RA3/same.md", "text")
    doc = next(doc for doc in import_source(tmp_path).documents if doc.relative_path == "RA1/note.md")
    assert [resource.status for resource in doc.resources] == [
        "local_exists", "missing_local", "ambiguous_reference", "outside_source",
    ]


def test_symlinks_are_never_followed_including_internal(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("forbidden")
    (source / "escape.md").symlink_to(outside)
    (source / "folder").symlink_to(tmp_path, target_is_directory=True)
    write(source, "safe.md", "safe")
    (source / "internal.md").symlink_to(source / "safe.md")
    result = import_source(source)
    assert [doc.relative_path for doc in result.documents] == ["safe.md"]
    assert len([w for w in result.warnings if w.code == "symlink_ignored"]) == 3
    with pytest.raises(ValueError):
        import_source(source / "folder")


def test_excluded_documents_and_hardlink_alias_never_opened(tmp_path, monkeypatch):
    for filename in EXCLUSIONS:
        write(tmp_path, "RA1/" + filename, "synthetic excluded fixture")
    os.link(tmp_path / "RA1" / next(iter(EXCLUSIONS)), tmp_path / "alias.md")
    write(tmp_path, "allowed.md", "safe")
    original = importer._read_file
    calls = []
    def read(fd, relative, *args):
        calls.append(relative)
        assert relative == "allowed.md"
        return original(fd, relative, *args)
    monkeypatch.setattr(importer, "_read_file", read)
    result = import_source(tmp_path)
    assert calls == ["allowed.md"]
    assert len(result.inventory) == 4
    assert len(result.documents) == 1
    assert all(entry.document_id is None for entry in result.inventory if entry.status != "processed")
    assert prepare_summary(result)["state"] == "OK_CON_EXCLUSIONES"


def test_read_errors_invalid_utf8_and_max_size(tmp_path, monkeypatch):
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"\xff")
    write(tmp_path, "large.md", "123456789")
    write(tmp_path, "denied.md", "ok")
    original = importer._read_file
    def read(fd, relative, *args):
        if relative == "denied.md":
            raise PermissionError("synthetic")
        return original(fd, relative, *args)
    monkeypatch.setattr(importer, "_read_file", read)
    result = import_source(tmp_path, max_document_bytes=5)
    assert not result.documents
    assert {entry.status for entry in result.inventory} == {"read_error"}
    assert prepare_summary(result)["state"] == "ERROR"


def test_replaced_file_and_directory_cannot_escape(tmp_path):
    write(tmp_path, "RA1/safe.md", "first")
    expected = (tmp_path / "RA1/safe.md").stat()
    (tmp_path / "RA1/safe.md").unlink()
    outside = tmp_path / "outside.md"
    outside.write_text("external")
    (tmp_path / "RA1/safe.md").symlink_to(outside)
    root_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(OSError):
            importer._read_file(root_fd, "RA1/safe.md", expected, 1000)
        with pytest.raises(ValueError):
            importer._read_file(root_fd, "../outside.md", expected, 1000)
    finally:
        os.close(root_fd)


def test_chunking_overlap_order_context_and_stable_ids(tmp_path):
    text = "# Main\n" + "paragraph 0123456789\n" * 20 + "\n## Other\n" + "other text\n" * 10
    write(tmp_path, "RA2/note.md", text)
    first = import_source(tmp_path)
    second = import_source(tmp_path)
    doc, = first.documents
    chunks = chunk_document(doc, max_chars=80, overlap=10)
    assert chunks == chunk_document(second.documents[0], max_chars=80, overlap=10)
    assert len({chunk.id for chunk in chunks}) == len(chunks)
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    assert [chunk.start for chunk in chunks] == sorted(chunk.start for chunk in chunks)
    for chunk in chunks:
        assert 0 < len(chunk.text) <= 80
        assert chunk.text == doc.text[chunk.start:chunk.end]
        assert chunk.learning_outcome_code == "RA2"
        assert chunk.document_id == doc.id
        assert chunk.source_sha256 == doc.sha256
        assert chunk.heading_path in {("Main",), ("Main", "Other")}
    assert any(a.end > b.start for a, b in zip(chunks, chunks[1:]))
    covered = {i for chunk in chunks for i in range(chunk.start, chunk.end)}
    assert all(i in covered for i, char in enumerate(doc.text) if not char.isspace())
    assert chunk_document(doc, max_chars=80, overlap=0) != chunks


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (10, -1), (5, 6)])
def test_invalid_chunk_options(tmp_path, size, overlap):
    write(tmp_path, "note.md", "text")
    with pytest.raises(ValueError):
        chunk_document(import_source(tmp_path).documents[0], max_chars=size, overlap=overlap)


def test_document_id_stable_across_content_changes_and_source_changes(tmp_path):
    path = write(tmp_path, "RA1/note.md", "text")
    first = import_source(tmp_path).documents[0]
    path.write_text("changed")
    second = import_source(tmp_path).documents[0]
    assert first.id == second.id
    assert first.sha256 != second.sha256
    assert chunk_document(first)[0].id != chunk_document(second)[0].id
    assert import_source(tmp_path, source_repository="different").documents[0].id != first.id


def test_lab_context_and_license_metadata(tmp_path):
    write(tmp_path, "RA1/Hydra John ZIP.md", "# Authorized lab\n[license](https://creativecommons.org/licenses/by-nc-sa/3.0/)")
    doc = import_source(tmp_path).documents[0]
    assert doc.requires_teacher_authorized_lab
    assert chunk_document(doc)[0].requires_teacher_authorized_lab
    assert doc.license_references == ("https://creativecommons.org/licenses/by-nc-sa/3.0/",)


def test_source_unchanged_and_no_attachment_bytes_read(tmp_path, monkeypatch):
    path = write(tmp_path, "note.md", "![image](asset.png)\ntext")
    attachment = tmp_path / "asset.png"
    attachment.write_bytes(b"not-read")
    before = (path.read_bytes(), path.stat().st_mtime_ns, attachment.stat().st_mtime_ns)
    original = importer._read_file
    def read(fd, relative, *args):
        assert relative.endswith(".md")
        return original(fd, relative, *args)
    monkeypatch.setattr(importer, "_read_file", read)
    result = import_source(tmp_path)
    assert before == (path.read_bytes(), path.stat().st_mtime_ns, attachment.stat().st_mtime_ns)
    assert result.attachments == ("asset.png",)


def test_checker_summary_and_metadata_inventory_without_fragments(tmp_path, capsys):
    write(tmp_path, "RA4/note.md", "# Heading\nBODY_PRIVATE_MARKER\n![image](missing.png)")
    assert main(["--source-root", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "RA4: 1 detectados; 1 procesados" in output
    assert "BODY_PRIVATE_MARKER" not in output
    assert main(["--source-root", str(tmp_path), "--inventory"]) == 0
    output = capsys.readouterr().out
    assert "BODY_PRIVATE_MARKER" not in output
    inventory = json.loads(output)
    assert inventory["summary"]["image_references"] == 1
    assert inventory["documents"][0]["sha256"]
    assert "text" not in inventory["documents"][0]
    assert "chunks" not in inventory["documents"][0]


def test_checker_errors_and_required_explicit_root(tmp_path, capsys):
    assert main(["--source-root", str(tmp_path / "absent")]) == 2
    with pytest.raises(SystemExit):
        main([])
    with pytest.raises(SystemExit):
        main(["--source-root", str(tmp_path), "--max-chars", "0"])


def test_heading_hashes_are_not_removed_from_csharp_titles():
    parsed = parse_markdown("# C#\n\n## Topic ##\n", "fallback")
    assert [h.title for h in parsed.headings] == ["C#", "Topic"]


def test_content_modules_import_without_backend_services():
    import subprocess
    import sys
    script = '''
import sys
from app.content import importer, markdown, chunking, check_import
assert "app.db.session" not in sys.modules
assert "app.db.migrations" not in sys.modules
assert "sqlalchemy" not in sys.modules
assert "psycopg" not in sys.modules
assert "fastapi" not in sys.modules
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_whitespace_overlap_does_not_duplicate_chunk_identifiers(tmp_path):
    write(tmp_path, "note.md", " a ")
    chunks = chunk_document(import_source(tmp_path).documents[0], max_chars=2, overlap=1)
    assert [chunk.text for chunk in chunks] == ["a"]
    assert len({chunk.id for chunk in chunks}) == len(chunks)


def test_malformed_http_target_is_reported_without_network(tmp_path):
    write(tmp_path, "note.md", "[broken](https:/example.invalid/path)")
    result = import_source(tmp_path)
    assert result.documents[0].resources[0].status == "invalid_reference"
    assert any(w.code == "invalid_reference" for w in result.warnings)
