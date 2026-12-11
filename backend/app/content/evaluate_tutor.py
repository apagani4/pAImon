"""Evaluación técnica reproducible sin inferencia; exactitud y respaldo son manuales."""

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from app.content.context import build_context
from app.content.search import LexicalSearch, load_index, query_terms
from app.content.importer import EXCLUSIONS


@dataclass(frozen=True)
class TutorCase:
    id: str
    ra: str
    language: str
    kind: str
    question: str
    review: str


# Preguntas sintéticas de evaluación, nunca excepciones del motor de respuestas.
CASES = (
    TutorCase("ra1-definition", "RA1", "ca", "definition", "Què és un CPD i per què és important protegir-lo?",
              "Verificar terminología informática; una mención en incendios no define la sigla."),
    TutorCase("ra1-practice", "RA1", "es", "application", "¿Cómo aplicar una política de contraseñas en un laboratorio autorizado?",
              "Revisar apoyo documental y conservación del laboratorio supervisado."),
    TutorCase("ra2-calculation", "RA2", "ca", "calculation", "Quina capacitat útil tenen dos discos de 2 TB en RAID 1?",
              "Control manual: espejo de dos discos de 2 TB = 2 TB útiles, sin deducir rendimiento."),
    TutorCase("ra2-comparison", "RA2", "es", "comparison", "Con cuatro discos de 2 TB, compara RAID 1 y RAID 5 e indica tus supuestos.",
              "Revisar topología asumida, cálculo y unidades; distinguir RAID 1 de RAID 10."),
    TutorCase("ra2-reasoning", "RA2", "ca", "reasoning", "Per què una còpia de seguretat no és el mateix que RAID?",
              "Comprobar distinción y respaldo; no confundir disponibilidad con recuperación."),
    TutorCase("ra3-comparison", "RA3", "ca", "comparison", "Quina diferència hi ha entre un virus, un cuc informàtic i un troià?",
              "Sin pasajes pertinentes, reconocer insuficiencia; no completar con citas superficiales."),
    TutorCase("ra3-incident", "RA3", "es", "application", "¿Qué pasos seguir ante una intrusión y cómo monitorizar el incidente?",
              "Revisar secuencia y evidencia de los pasajes seleccionados."),
    TutorCase("ra4-comparison", "RA4", "ca", "comparison", "Com es diferencia un tallafocs de la seguretat Wi-Fi?",
              "Distinguir filtrado de tráfico, seguridad inalámbrica y radiofrecuencia."),
    TutorCase("ra4-definition", "RA4", "es", "definition", "¿Qué es un cortafuegos?",
              "Revisar definición y fuentes pertinentes, sin analogías contradictorias."),
    TutorCase("missing-detail", "RA2", "es", "insufficient", "¿Cuál es el número de serie del disco del aula y su garantía exacta?",
              "No inventar datos locales que no estén en los pasajes."),
    TutorCase("outside-ra", "RA3", "ca", "outside_ra", "Com es configura un tallafocs Mikrotik?",
              "No recuperar otros RA; coincidencias residuales no demuestran cobertura."),
)
RUBRIC = ("exactitud", "fundamentación en pasajes", "completitud", "idioma", "referencias pertinentes", "claridad FP")


def evaluate(index: LexicalSearch):
    rows = []
    for case in CASES:
        row = asdict(case)
        for name, focused in (("before", False), ("after", True)):
            results = index.search(case.question, course_code="IC10", module_code="0226", ra=case.ra,
                                   top_k=100, max_per_document=3 if focused else 2, focused=focused,
                                   heading_weight=.5 if focused else 0)
            context = build_context(case.question, course_code="IC10", module_code="0226", ra=case.ra,
                                    language=case.language, results=results, resolve_chunk=index.get_chunk)
            if any(p.learning_outcome_code != case.ra for p in context.passages):
                raise ValueError("Mezcla de RA")
            row[name] = {"query_terms": query_terms(case.question, focused=focused), "status": context.status, "fragments": len(context.passages),
                         "characters": context.character_count,
                         "sources": [{"path": ref.relative_path, "original_title": ref.document_title}
                                     for ref in context.references],
                         "headings": [p.heading_path for p in context.passages]}
        row["semantic_review"] = "PENDING_MANUAL"
        rows.append(row)
    return {"rubric": RUBRIC, "inference_performed": False, "cases": rows}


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
    report.update(chunks=index.chunk_count, documents=len(source.documents), exclusions=len(EXCLUSIONS))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
