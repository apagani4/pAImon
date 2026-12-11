"""Comparación local reproducible: etiquetas técnicas por tema, no evaluación docente."""

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from app.content.importer import stable_id
from app.content.search import LexicalSearch, load_index


@dataclass(frozen=True)
class EvaluationCase:
    id: str
    ra: str
    query: str
    expected_documents: tuple[str, ...]


# Expectativas fijadas por temática/títulos ya identificados, no por el ranking.
# Hit@5 indica presencia de documento candidato; no juzga la calidad del pasaje.
CASES = (
    EvaluationCase("ra1-ca", "RA1", "Com protegir les contrasenyes?", (
        "RA1/IC10-0226-RA1-Polítiques de contrasenyes.md",
        "RA1/IC10-0226-RA1-Implementació  de la Política de Contrasenyes.md")),
    EvaluationCase("ra1-es", "RA1", "¿Cómo gestionar las contraseñas?", (
        "RA1/IC10-0226-RA1-Polítiques de contrasenyes.md",
        "RA1/IC10-0226-RA1-Implementació  de la Política de Contrasenyes.md")),
    EvaluationCase("ra2-ca", "RA2", "Què és una còpia de seguretat?", (
        "RA2/IC10-0226-RA2-Política de còpies de seguretat.md",)),
    EvaluationCase("ra2-es", "RA2", "¿Cómo hacer una copia de seguridad?", (
        "RA2/IC10-0226-RA2-Política de còpies de seguretat.md",)),
    EvaluationCase("ra3-ca", "RA3", "Com funciona la detecció d'intrusions?", (
        "RA3/IC10-0226-RA3-SOC.md",)),
    EvaluationCase("ra3-es", "RA3", "¿Cómo funciona la detección de intrusiones?", (
        "RA3/IC10-0226-RA3-SOC.md",)),
    EvaluationCase("ra4-ca", "RA4", "Com funciona un tallafocs?", (
        "RA4/IC10-0226-RA4-Tallafocs.md",
        "RA4/IC10-0226-RA4-Tallafocs a Mikrotik.md")),
    EvaluationCase("ra4-es", "RA4", "¿Cómo funciona un cortafuegos?", (
        "RA4/IC10-0226-RA4-Tallafocs.md",
        "RA4/IC10-0226-RA4-Tallafocs a Mikrotik.md")),
    EvaluationCase("ra4-regression", "RA4", "cortafocs cortafuegos", (
        "RA4/IC10-0226-RA4-Tallafocs.md",
        "RA4/IC10-0226-RA4-Tallafocs a Mikrotik.md")),
)


def evaluate(index: LexicalSearch, cases=CASES):
    rows = []
    modes = (("original", False, 0), ("expanded", True, 0), ("expanded_diverse", True, 2))
    for case in cases:
        row = asdict(case)
        for name, expand, limit in modes:
            results = index.search(case.query, course_code="IC10", module_code="0226",
                                   ra=case.ra, top_k=5, expand=expand, max_per_document=limit)
            if any(result.learning_outcome_code != case.ra for result in results):
                raise ValueError("Resultado fuera del RA solicitado")
            row[name] = {
                "hit_at_5": any(r.relative_path in case.expected_documents for r in results),
                "unique_documents": len({r.document_id for r in results}),
                "results": [asdict(result) for result in results],
            }
            for result in row[name]["results"]:
                del result["preview"]
        row["hit_delta"] = int(row["expanded_diverse"]["hit_at_5"]) - int(row["original"]["hit_at_5"])
        rows.append(row)
    return {"label_basis": "Technical topic/title expectations; not teacher-reviewed relevance",
            "top_k": 5, "cases": rows,
            "hits": {name: sum(row[name]["hit_at_5"] for row in rows) for name, _, _ in modes}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        index, source = load_index(args.source_root)
        report = evaluate(index)
    except (OSError, ValueError):
        print("ERROR: fuente no accesible o evaluación incompatible")
        return 2
    report.update({"chunks": index.chunk_count, "documents": len(source.documents),
                   "warnings": len(source.warnings),
                   "source_manifest": stable_id(*(f"{doc.relative_path}:{doc.sha256}" for doc in source.documents)),
                   "expected_documents_missing": sorted({path for case in CASES for path in case.expected_documents}
                                                        - {doc.relative_path for doc in source.documents})})
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
