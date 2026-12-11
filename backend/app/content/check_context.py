"""Pregunta → recuperación → contexto real en RAM, salida solo de metadatos."""

import argparse
import json
from pathlib import Path

from app.content.tutor import prepare_tutor_context
from app.content.search import load_index


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--course", default="IC10")
    parser.add_argument("--module", default="0226")
    parser.add_argument("--ra", required=True, choices=("RA1", "RA2", "RA3", "RA4"))
    parser.add_argument("--language", required=True, choices=("ca", "es"))
    parser.add_argument("--max-fragments", type=int, default=5)
    parser.add_argument("--max-chars", type=int, default=16000)
    parser.add_argument("--diagnostics", action="store_true", help="Metadatos y motivos de selección; sin cuerpos")
    args = parser.parse_args(argv)
    if not args.query.strip() or not 1 <= args.max_fragments <= 100 or args.max_chars < 1:
        parser.error("Pregunta vacía o límites incompatibles")
    try:
        index, source = load_index(args.source_root)
        diagnostics = [] if args.diagnostics else None
        results, prepared = prepare_tutor_context(index, args.query, course_code=args.course,
                                                  module_code=args.module, ra=args.ra, language=args.language,
                                                  max_fragments=args.max_fragments, max_chars=args.max_chars,
                                                  diagnostics=diagnostics)
    except (OSError, ValueError):
        print("ERROR: fuente, filtros o presupuesto incompatibles; contexto no preparado")
        return 2
    references = {ref.citation_id: ref for ref in prepared.references}
    summary = {
        "question": prepared.question, "course": args.course, "module": args.module,
        "ra": args.ra, "language": args.language, "available_chunks": index.chunk_count,
        "source_warnings": len(source.warnings), "retrieved_candidates": len(results),
        "selected_fragments": len(prepared.passages), "context_characters": prepared.character_count,
        "max_characters": args.max_chars, "status": prepared.status,
        "sources": [{"citation_id": passage.citation_id, "chunk_id": passage.chunk_id,
                     "document_id": passage.document_id,
                     "document_title": references[passage.citation_id].document_title,
                     "relative_path": references[passage.citation_id].relative_path,
                     "heading_path": passage.heading_path, "ra": passage.learning_outcome_code,
                     "requires_teacher_authorized_lab": passage.requires_teacher_authorized_lab}
                    for passage in prepared.passages],
    }
    if diagnostics is not None:
        summary["candidates"] = diagnostics
        summary["candidate_trace_limit"] = 100
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
