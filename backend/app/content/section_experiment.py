"""Experimento offline: unidades acotadas, nunca se envían al tutor/Ollama."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from app.content.context import build_context
from app.content.search import load_index
from app.content.tutor import prepare_tutor_context
from app.content.evaluate_tutor import CASES, TutorCase

MAX_MEMBERS = 4
MAX_MEMBER_CHARS = 600
MAX_UNIT_CHARS = 1800
MAX_ORDINAL_SPAN = 6


def experiment(index, question, *, ra, language, strategy, max_chars=16000):
    if strategy not in {'A', 'B', 'C'}:
        raise ValueError('Estrategia incompatible')
    options = dict(course_code='IC10', module_code='0226', ra=ra, top_k=100,
                   focused=True, heading_weight=.5)
    raw = index.search(question, max_per_document=0, **options)
    if strategy == 'A':
        _, baseline = prepare_tutor_context(index, question, course_code='IC10', module_code='0226',
                                            ra=ra, language=language, max_chars=max_chars)
        allowed = {p.chunk_id for p in baseline.passages}
        raw = tuple(r for r in raw if r.chunk_id in allowed)
    units, accepted, seen, per_doc, sections = [], [], set(), Counter(), set()
    prepared = build_context(question, course_code='IC10', module_code='0226', ra=ra,
                             language=language, results=(), resolve_chunk=index.get_chunk, max_chars=max_chars)
    accepted_size = prepared.character_count
    for result in raw:
        if len(units) == 5:
            break
        key = (result.source_repository, result.document_id)
        section = (key, result.heading_path)
        if result.chunk_id in seen or per_doc[key] >= 3 or (strategy == 'B' and section in sections):
            continue
        members = [result]
        seed = index.get_chunk(result.chunk_id)
        if seed is None or len(seed.text) > MAX_UNIT_CHARS:
            continue
        # Solo candidatos puntuados del mismo subárbol explícito, no documento entero.
        if strategy == 'C' and seed and len(seed.text) <= MAX_MEMBER_CHARS and len(seed.heading_path) >= 2:
            prefix = seed.heading_path[:2]
            for candidate in raw:
                chunk = index.get_chunk(candidate.chunk_id)
                if (candidate.chunk_id == result.chunk_id or candidate.chunk_id in seen or not chunk
                        or (candidate.source_repository, candidate.document_id) != key
                        or chunk.heading_path[:2] != prefix or len(chunk.text) > MAX_MEMBER_CHARS
                        or max([index.get_chunk(r.chunk_id).ordinal for r in members] + [chunk.ordinal])
                           - min([index.get_chunk(r.chunk_id).ordinal for r in members] + [chunk.ordinal]) > MAX_ORDINAL_SPAN):
                    continue
                if len(members) == MAX_MEMBERS:
                    break
                if sum(len(index.get_chunk(r.chunk_id).text) for r in members) + len(chunk.text) <= MAX_UNIT_CHARS:
                    members.append(candidate)
            members.sort(key=lambda r: index.get_chunk(r.chunk_id).ordinal)
        candidate_context = build_context(question, course_code='IC10', module_code='0226', ra=ra,
                                          language=language, results=accepted + members,
                                          resolve_chunk=index.get_chunk, max_fragments=20, max_chars=max_chars)
        # No aceptar agrupaciones parcialmente descartadas por filtros/presupuesto.
        ids = {p.chunk_id for p in candidate_context.passages}
        if not all(r.chunk_id in ids for r in accepted + members):
            continue
        by_id = {p.chunk_id: p for p in candidate_context.passages}
        candidate_units = units + [[r.chunk_id for r in members]]
        envelope = {"tutor_instructions": candidate_context.tutor_instructions,
                    "question": question, "filters": asdict(candidate_context.filters),
                    "units": [[asdict(by_id[i]) for i in unit] for unit in candidate_units],
                    "references": [asdict(r) for r in candidate_context.references]}
        size = len(json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
        if size > max_chars:
            continue
        accepted_size = size
        units, prepared = candidate_units, candidate_context
        accepted += members
        seen.update(r.chunk_id for r in members)
        sections.update((key, r.heading_path) for r in members)
        per_doc[key] += 1
    # Salida solo de metadatos; los cuerpos se usan únicamente en RAM.
    return {"units": units, "original_fragments": len(prepared.passages),
            "characters": accepted_size,
            "body_characters": sum(len(p.text) for p in prepared.passages),
            "documents": len(prepared.references),
            "passages": [{"chunk_id": p.chunk_id, "document_id": p.document_id,
                          "citation_id": p.citation_id, "heading_path": p.heading_path,
                          "ra": p.learning_outcome_code,
                          "path": index.get_chunk(p.chunk_id).relative_path} for p in prepared.passages]}


EXTRA = TutorCase('raid-enumeration', 'RA2', 'ca', 'enumeration',
    'Una empresa té quatre discos de 2 TB. Quines configuracions RAID permeten tolerar la fallada d’un disc i quina capacitat útil ofereix cadascuna?',
    'Cobertura estructural, no validación matemática ni semántica.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        index, source = load_index(args.source_root)
        rows = [{"case": asdict(case), "strategies": {s: experiment(index, case.question, ra=case.ra,
                  language=case.language, strategy=s) for s in ('A', 'B', 'C')}} for case in (*CASES, EXTRA)]
    except (ValueError, OSError):
        print('ERROR: fuente o presupuesto incompatible')
        return 2
    print(json.dumps({"inference": False, "production_changed": False, "chunks": index.chunk_count,
                      "documents": len(source.documents), "cases": rows}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
