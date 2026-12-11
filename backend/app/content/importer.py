"""Inventario IC10 de solo lectura, acotado por descriptores y sin seguir symlinks."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import unicodedata
from urllib.parse import unquote, urlsplit

from app.content.markdown import Heading, Reference, parse_markdown

SOURCE_REPOSITORY = "https://github.com/madyyelf/ApuntsLacetanica.git"
EXCLUSIONS = {
    "IC10-RA1-TREBALL Implementar política de contrasenyes a Linux.md": "quarantined_security_review",
    "IC10-0226-RA1-SAIs.md": "hold_rights_review",
}


def stable_id(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def classification(name: str) -> str | None:
    normalized = unicodedata.normalize("NFC", name).casefold()
    return next((value for key, value in EXCLUSIONS.items()
                 if unicodedata.normalize("NFC", key).casefold() == normalized), None)


def detect_ra(relative_path: str) -> str | None:
    found = {part for part in PurePosixPath(relative_path).parts[:-1] if part in {"RA1", "RA2", "RA3", "RA4"}}
    return next(iter(found)) if len(found) == 1 else None


@dataclass(frozen=True)
class Resource:
    kind: str
    target: str
    line: int
    syntax: str
    status: str
    relative_path: str | None = None


@dataclass(frozen=True)
class Document:
    id: str
    course_code: str
    module_code: str
    learning_outcome_code: str | None
    title: str
    relative_path: str
    sha256: str
    source_repository: str
    text: str
    headings: tuple[Heading, ...]
    resources: tuple[Resource, ...]
    license_references: tuple[str, ...]
    requires_teacher_authorized_lab: bool


@dataclass(frozen=True)
class InventoryEntry:
    relative_path: str
    learning_outcome_code: str | None
    status: str
    document_id: str | None


@dataclass(frozen=True)
class Warning:
    path: str
    code: str
    target: str | None = None


@dataclass(frozen=True)
class ImportResult:
    inventory: tuple[InventoryEntry, ...]
    documents: tuple[Document, ...]
    warnings: tuple[Warning, ...]
    attachments: tuple[str, ...]


def _fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _scan(directory_fd, prefix, files, warnings):
    with os.scandir(directory_fd) as entries:
        for entry in sorted(entries, key=lambda item: item.name):
            relative = prefix / entry.name
            if entry.is_symlink():
                warnings.append(Warning(str(relative), "symlink_ignored"))
            elif entry.is_dir(follow_symlinks=False):
                try:
                    child_fd = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
                    try:
                        _scan(child_fd, relative, files, warnings)
                    finally:
                        os.close(child_fd)
                except OSError:
                    warnings.append(Warning(str(relative), "directory_unreadable"))
            elif entry.is_file(follow_symlinks=False):
                files[str(relative)] = entry.stat(follow_symlinks=False)


def _read_file(root_fd, relative, expected, max_bytes):
    directory_fd = os.dup(root_fd)
    try:
        parts = PurePosixPath(relative).parts
        if not parts or any(part in {"..", "/"} for part in parts):
            raise ValueError("Ruta incompatible")
        for part in parts[:-1]:
            child_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = child_fd
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or _fingerprint(before) != _fingerprint(expected):
                raise OSError("Archivo cambiado durante inventario")
            if before.st_size > max_bytes:
                raise ValueError("Documento demasiado grande")
            data = stream.read(max_bytes + 1)
            if len(data) > max_bytes or _fingerprint(os.fstat(stream.fileno())) != _fingerprint(before):
                raise OSError("Archivo cambiado durante lectura")
            return data
    finally:
        os.close(directory_fd)


def resolve_resource(reference: Reference, document_path: str, files: dict) -> Resource:
    def result(status, path=None):
        return Resource(reference.kind, reference.target, reference.line, reference.syntax, status, path)
    if reference.unresolved:
        return result("undefined_reference")
    target = reference.target.strip()
    try:
        url = urlsplit(target)
    except ValueError:
        return result("invalid_reference")
    if url.scheme in {"http", "https"}:
        return result("external_unchecked" if url.netloc else "invalid_reference")
    if url.netloc:
        return result("external_unchecked")
    if url.scheme:
        return result("outside_source" if url.scheme == "file" else "scheme_unchecked")
    path = unquote(url.path).replace("\\", "/").strip()
    if not path:
        return result("anchor_unchecked")
    if path.startswith("/"):
        return result("outside_source")
    base = str(PurePosixPath(document_path).parent)
    local = posixpath.normpath(posixpath.join(base, path))
    if local == ".." or local.startswith("../"):
        return result("outside_source")
    candidates = [local]
    if reference.syntax == "wiki":
        if not PurePosixPath(path).suffix:
            candidates += [local + ".md"]
        rooted = posixpath.normpath(path)
        if rooted != ".." and not rooted.startswith("../"):
            candidates += [rooted, rooted + ".md"]
    found = {candidate for candidate in candidates if candidate in files}
    if not found and reference.syntax == "wiki" and "/" not in path:
        names = {path, path + ".md"}
        found = {name for name in files if PurePosixPath(name).name in names}
    if len(found) > 1:
        return result("ambiguous_reference")
    if found:
        chosen = next(iter(found))
        return result("excluded_target" if classification(PurePosixPath(chosen).name) else "local_exists", chosen)
    return result("missing_local")


def import_source(source_root: Path, *, source_repository: str = SOURCE_REPOSITORY,
                  max_document_bytes: int = 8_000_000) -> ImportResult:
    if max_document_bytes < 1:
        raise ValueError("max_document_bytes debe ser positivo")
    root = Path(source_root).absolute()
    if root.resolve(strict=True) != root:
        raise ValueError("La raíz o sus ancestros no pueden ser symlinks")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    files = {}
    warnings = []
    inventory = []
    documents = []
    try:
        _scan(root_fd, PurePosixPath(), files, warnings)
        excluded_inodes = {(info.st_dev, info.st_ino): classification(PurePosixPath(name).name)
                           for name, info in files.items() if classification(PurePosixPath(name).name)}
        for relative, info in sorted(files.items()):
            if PurePosixPath(relative).suffix.lower() != ".md":
                continue
            ra = detect_ra(relative)
            excluded = classification(PurePosixPath(relative).name) or excluded_inodes.get((info.st_dev, info.st_ino))
            if excluded:
                inventory.append(InventoryEntry(relative, ra, excluded, None))
                warnings.append(Warning(relative, excluded))
                continue
            document_id = stable_id(source_repository, "IC10", "0226", relative)
            try:
                data = _read_file(root_fd, relative, info, max_document_bytes)
                parsed = parse_markdown(data.decode("utf-8-sig"), PurePosixPath(relative).stem)
            except (OSError, UnicodeError, ValueError):
                inventory.append(InventoryEntry(relative, ra, "read_error", document_id))
                warnings.append(Warning(relative, "read_error"))
                continue
            resources = tuple(resolve_resource(ref, relative, files) for ref in parsed.references)
            for resource in resources:
                if resource.status not in {"local_exists", "external_unchecked", "anchor_unchecked"}:
                    warnings.append(Warning(relative, resource.status, resource.target))
            if not parsed.text.strip():
                warnings.append(Warning(relative, "empty_document"))
            if len({p for p in PurePosixPath(relative).parts[:-1] if p in {"RA1", "RA2", "RA3", "RA4"}}) > 1:
                warnings.append(Warning(relative, "ambiguous_ra_path"))
            licenses = tuple(sorted({ref.target for ref in resources if "creativecommons.org/" in ref.target}))
            name = PurePosixPath(relative).name.casefold()
            lab = any(word in name for word in ("hydra", "john", "zip"))
            documents.append(Document(document_id, "IC10", "0226", ra, parsed.title, relative,
                                      hashlib.sha256(data).hexdigest(), source_repository, parsed.text,
                                      parsed.headings, resources, licenses, lab))
            inventory.append(InventoryEntry(relative, ra, "processed", document_id))
    finally:
        os.close(root_fd)
    attachments = tuple(sorted(name for name in files if PurePosixPath(name).suffix.lower() != ".md"))
    return ImportResult(tuple(inventory), tuple(documents), tuple(warnings), attachments)
