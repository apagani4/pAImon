"""Cobertura de etiquetas propuestas, nunca verificación semántica del tutor."""
import argparse
import json
from pathlib import Path
from app.content.search import load_index
from app.content.section_experiment import experiment, EXTRA
from app.content.evaluate_tutor import CASES


def assess(selection, sheet):
    gaps = sheet.get('answerability_gaps', [])
    reasoning = sheet.get('reasoning_requirements', [])
    for item in gaps + reasoning:
        if item.get('status') not in {'open', 'resolved_by_review'}:
            raise ValueError('Estado de revisión incompatible')
    blockers = [item['id'] for item in gaps + reasoning if item['status'] == 'open']
    ids = {p['chunk_id'] for p in selection['passages']}
    requirements = sheet['requirements']
    covered = [r['id'] for r in requirements if set(r['chunk_ids']) <= ids]
    essential = {i for r in requirements for i in r['chunk_ids']}
    complement = set(sheet['complementary_ids']) - essential
    secondary = set(sheet['secondary_ids']) - essential - complement
    relevant = essential | complement
    roles = {}
    for requirement in requirements:
        role = requirement.get('evidence_role', 'unspecified')
        if role not in {'unspecified', 'support_candidate', 'exclusion_candidate', 'conditional_candidate'}:
            raise ValueError('Rol de evidencia incompatible')
        counts = roles.setdefault(role, {'required': 0, 'covered': 0})
        counts['required'] += 1
        counts['covered'] += requirement['id'] in covered
    return dict(documentary_coverage_only=True, role_coverage=roles,
                unresolved_answerability_items=blockers, reasoning_verified_automatically=False,
                covered_requirements=covered, required_count=len(requirements),
                coverage=len(covered)/len(requirements) if requirements else None,
                omitted_requirements=[r['id'] for r in requirements if r['id'] not in covered],
                present_in_corpus_not_retrieved=sorted(essential-ids),
                relevant_ids=sorted(ids & relevant), secondary_ids=sorted(ids & secondary),
                unjudged_ids=sorted(ids-relevant-secondary),
                proposed_sufficiency=('SUFFICIENT_PROPOSED' if requirements and len(covered)==len(requirements)
                                      and sheet['corpus_answerability']=='complete_proposed' and not blockers else
                                      'PARTIAL_PROPOSED' if ids & relevant else 'NO_SUPPORT_IDENTIFIED'),
                fragments=len(ids), documents=selection['documents'], characters=selection['characters'],
                within_budget=selection['characters']<=16000 and len(selection['units'])<=5)


def evaluate(index, source, labels):
    documents={d.relative_path:d.sha256 for d in source.documents}
    if documents != labels['source_hashes']:
        raise ValueError('Fuente cambiada: etiquetas requieren nueva revisión')
    cases=(*CASES, EXTRA)
    if {c.id for c in cases} != {s['case_id'] for s in labels['sheets']}:
        raise ValueError('Fichas incompatibles')
    rows=[]
    for case in cases:
        sheet=next(s for s in labels['sheets'] if s['case_id']==case.id)
        if any(not r['chunk_ids'] for r in sheet['requirements']):
            raise ValueError('Evidencia imprescindible vacía')
        ids={i for r in sheet['requirements'] for i in r['chunk_ids']}
        ids.update(sheet['complementary_ids']); ids.update(sheet['secondary_ids'])
        if any(not index.get_chunk(i) or index.get_chunk(i).learning_outcome_code!=case.ra for i in ids):
            raise ValueError('Etiqueta fuera de corpus o RA')
        results={}
        for strategy in ('A','B','C'):
            selection=experiment(index,case.question,ra=case.ra,language=case.language,strategy=strategy)
            metrics=assess(selection,sheet)
            from collections import Counter
            quotas=Counter(index.get_chunk(unit[0]).document_id for unit in selection['units'])
            metrics['within_restrictions'] = (all(v<=3 for v in quotas.values()) and
                all(p['ra']==case.ra and index.get_chunk(p['chunk_id']) is not None for p in selection['passages']) and
                all(len(u)<=4 for u in selection['units']))
            results[strategy]=dict(metrics=metrics,selection=selection)
        rows.append(dict(case_id=case.id,question=case.question,ra=case.ra,language=case.language,
                         label_status='CODEX_PROPOSAL_PENDING_HUMAN_REVIEW',sheet=sheet,strategies=results))
    return dict(inference=False,production_changed=False,semantic_validation=False,cases=rows)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--labels',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        index,source=load_index(args.source_root)
        report=evaluate(index,source,json.loads(args.labels.read_text(encoding='utf-8')))
    except (ValueError,OSError,KeyError,TypeError):
        print('ERROR: fuente o etiquetas incompatibles; revisar fichas')
        return 2
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
