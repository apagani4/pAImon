"""Inferencia explícita del operador; no persiste preguntas, respuestas o contextos."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from app.content.ollama import OllamaClient, OllamaConfig
from app.content.search import load_index
from app.content.tutor import answer_question


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--ra", required=True, choices=("RA1", "RA2", "RA3", "RA4"))
    parser.add_argument("--language", required=True, choices=("ca", "es"))
    parser.add_argument("--course", default="IC10")
    parser.add_argument("--module", default="0226")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11435")
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--num-predict", type=int, default=1024)
    parser.add_argument("--num-ctx", type=int, default=None, help="Ventana explícita 1..32768; omitida por defecto")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--max-fragments", type=int, default=5)
    parser.add_argument("--max-chars", type=int, default=16000)
    parser.add_argument("--diagnostics-only", action="store_true",
                        help="Solo metadatos técnicos; no pregunta, respuesta ni contexto")
    args = parser.parse_args(argv)
    if not args.query.strip() or not 1 <= args.max_fragments <= 100 or args.max_chars < 1:
        parser.error("Pregunta o límites incompatibles")
    try:
        config = OllamaConfig(args.ollama_url, args.model, args.temperature, args.num_predict, args.timeout, num_ctx=args.num_ctx)
        index, source = load_index(args.source_root)
        result = answer_question(index, OllamaClient(config), args.query, course_code=args.course,
                                 module_code=args.module, ra=args.ra, language=args.language,
                                 max_fragments=args.max_fragments, max_chars=args.max_chars)
    except (OSError, ValueError):
        print("ERROR: configuración, fuente o presupuesto incompatible; inferencia no realizada")
        return 2
    if args.diagnostics_only:
        print(json.dumps({"status": result.status, "ra": result.learning_outcome_code,
                          "model": result.model, "error_code": result.error_code,
                          "metrics": asdict(result.generation_metrics) if result.generation_metrics else None,
                          "fragments": result.selected_fragments, "context_characters": result.context_characters,
                          "valid_citations": len(result.cited_references),
                          "warnings": [w.split(":", 1)[0] for w in result.citation_warnings]}, sort_keys=True))
        return 2 if result.status == "OLLAMA_ERROR" else 0
    output = asdict(result)
    output.pop("question")  # El operador ya la proporcionó; no es un registro de conversación.
    output.update(available_chunks=index.chunk_count, source_warnings=len(source.warnings),
                  citation_validation="Solo existencia de IDs; no demuestra respaldo de afirmaciones")
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 2 if result.status == "OLLAMA_ERROR" else 0


if __name__ == "__main__":
    raise SystemExit(main())
