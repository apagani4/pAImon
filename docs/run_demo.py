"""Ejecuta la demostración Markdown sintética usando el código de pAImon 2.0."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "backend"))

from app.content.chunking import chunk_document
from app.content.importer import import_source
from app.content.search import LexicalSearch
from app.content.tutor import prepare_tutor_context


QUERY = "¿Qué diferencia hay entre una copia de seguridad completa y una incremental?"
SOURCE_REPOSITORY = "synthetic://pAImon-2.0/docs/demo-corpus"


def main() -> int:
    source = import_source(REPOSITORY / "docs/demo-corpus", source_repository=SOURCE_REPOSITORY)
    chunks = tuple(chunk for document in source.documents for chunk in chunk_document(document))
    index = LexicalSearch(chunks)
    results = index.search(
        QUERY,
        course_code="IC10",
        module_code="0226",
        ra="RA1",
        top_k=3,
        preview_chars=220,
    )
    _, context = prepare_tutor_context(
        index,
        QUERY,
        course_code="IC10",
        module_code="0226",
        ra="RA1",
        language="es",
    )

    expected_scores = (5.337754270659, 4.616271810164, 2.278236632132)
    if (len(source.documents), index.chunk_count, len(source.warnings), len(results),
            context.status, len(context.passages), len(context.references)) != (4, 7, 0, 3, "READY", 4, 2):
        raise RuntimeError("La demostración ya no coincide con sus resultados documentados")
    if not all(math.isclose(result.score, expected, rel_tol=1e-12, abs_tol=1e-12)
               for result, expected in zip(results, expected_scores, strict=True)):
        raise RuntimeError("Las puntuaciones BM25 cambiaron; revisa docs/DEMO.md")

    output = {
        "documents": len(source.documents),
        "chunks": index.chunk_count,
        "import_warnings": len(source.warnings),
        "query": QUERY,
        "bm25_results": [
            {
                "document": result.relative_path,
                "title": result.document_title,
                "score": round(result.score, 12),
                "matched_terms": list(result.matched_terms),
                "preview": result.preview,
            }
            for result in results
        ],
        "context": {
            "status": context.status,
            "selected_passages": len(context.passages),
            "references": sorted({reference.document_title for reference in context.references}),
            "response_generated": False,
        },
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
