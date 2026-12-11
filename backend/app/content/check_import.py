"""Comprobador local: no persiste texto ni fragmentos y nunca consulta la red."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from app.content.chunking import chunk_document
from app.content.importer import SOURCE_REPOSITORY, import_source


def prepare_summary(result, *, max_chars=1600, overlap=200):
    chunks = [chunk for document in result.documents
              for chunk in chunk_document(document, max_chars=max_chars, overlap=overlap)]
    counts = Counter(entry.learning_outcome_code or "module" for entry in result.inventory)
    processed = Counter(doc.learning_outcome_code or "module" for doc in result.documents)
    statuses = Counter(entry.status for entry in result.inventory)
    warnings = Counter(warning.code for warning in result.warnings)
    references = [ref for doc in result.documents for ref in doc.resources]
    state = "ERROR" if statuses.get("read_error") or warnings.get("directory_unreadable") else (
        "OK_CON_EXCLUSIONES" if any(entry.status != "processed" for entry in result.inventory) else "OK"
    )
    return {
        "course_code": "IC10", "module_code": "0226", "detected_by_scope": dict(counts),
        "processed_by_scope": dict(processed), "detected_documents": len(result.inventory),
        "processed_documents": len(result.documents), "statuses": dict(statuses),
        "chunks": len(chunks), "image_references": sum(ref.kind == "image" for ref in references),
        "unique_image_targets": len({ref.target for ref in references if ref.kind == "image"}),
        "other_references": sum(ref.kind != "image" for ref in references),
        "local_attachment_files": len(result.attachments),
        "resource_statuses": dict(Counter(ref.status for ref in references)),
        "documents_with_license_references": sum(bool(doc.license_references) for doc in result.documents),
        "warnings": len(result.warnings), "warning_codes": dict(warnings),
        "max_chars": max_chars, "overlap": overlap, "state": state,
    }


def metadata_inventory(result):
    by_path = {doc.relative_path: doc for doc in result.documents}
    entries = []
    for entry in result.inventory:
        item = asdict(entry)
        doc = by_path.get(entry.relative_path)
        if doc is not None:
            item.update({
                "course_code": doc.course_code, "module_code": doc.module_code,
                "title": doc.title, "sha256": doc.sha256, "source_repository": doc.source_repository,
                "headings": [asdict(heading) for heading in doc.headings],
                "resources": [asdict(resource) for resource in doc.resources],
                "license_references": doc.license_references,
                "requires_teacher_authorized_lab": doc.requires_teacher_authorized_lab,
            })
        entries.append(item)
    return entries


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--source-repository", default=SOURCE_REPOSITORY)
    parser.add_argument("--max-chars", type=int, default=1600)
    parser.add_argument("--overlap", type=int, default=200)
    parser.add_argument("--inventory", action="store_true", help="Emitir JSON de metadatos sin cuerpos ni fragmentos")
    args = parser.parse_args(argv)
    if args.max_chars < 1 or not 0 <= args.overlap < args.max_chars:
        parser.error("Requiere max_chars > overlap >= 0")
    try:
        result = import_source(args.source_root, source_repository=args.source_repository)
        summary = prepare_summary(result, max_chars=args.max_chars, overlap=args.overlap)
    except (OSError, ValueError):
        print("ERROR: raíz no accesible o incompatible; no se ha procesado fuera de ella")
        return 2
    if args.inventory:
        print(json.dumps({"summary": summary, "documents": metadata_inventory(result),
                          "warnings": [asdict(warning) for warning in result.warnings],
                          "attachments": result.attachments}, ensure_ascii=False, sort_keys=True))
    else:
        print("Módulo: IC10 / 0226")
        for ra in ("RA1", "RA2", "RA3", "RA4", "module"):
            print(f"{ra}: {summary['detected_by_scope'].get(ra, 0)} detectados; "
                  f"{summary['processed_by_scope'].get(ra, 0)} procesados")
        print(f"Documentos detectados: {summary['detected_documents']}")
        print(f"Documentos procesados: {summary['processed_documents']}")
        print(f"Fragmentos generados: {summary['chunks']}")
        print(f"Imágenes referenciadas: {summary['image_references']}")
        print(f"Otros enlaces/recursos: {summary['other_references']}")
        print(f"Adjuntos locales (solo nombres): {summary['local_attachment_files']}")
        print(f"Advertencias: {summary['warnings']} {summary['warning_codes']}")
        print(f"Estado: {summary['state']}")
    return 2 if summary["state"] == "ERROR" else 0


if __name__ == "__main__":
    raise SystemExit(main())
