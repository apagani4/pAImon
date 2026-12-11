"""Métricas de etiquetas propuestas: no semántica ni inferencia."""
from copy import deepcopy
import socket
from types import SimpleNamespace
import pytest
from app.content.evidence_evaluation import assess, evaluate
from app.content.search import LexicalSearch
from test_tutor import chunk

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
 def forbidden(*a,**k): raise AssertionError('Red prohibida')
 monkeypatch.setattr(socket.socket,'connect',forbidden)
 monkeypatch.setattr(socket,'create_connection',forbidden)

def sheet():
 return dict(requirements=[dict(id='a',chunk_ids=['a','b'])],complementary_ids=['c'],secondary_ids=['d'],corpus_answerability='complete_proposed')
def selection(ids):
 return dict(passages=[dict(chunk_id=i) for i in ids],units=[[i] for i in ids],characters=3000,documents=1)

def test_more_fragments_not_more_essential_coverage():
 a=assess(selection(['a']),sheet()); c=assess(selection(['a','c','d','unknown']),sheet())
 assert a['coverage']==c['coverage']==0
 assert c['secondary_ids']==['d'] and c['unjudged_ids']==['unknown']
 assert c['omitted_requirements']==['a'] and c['present_in_corpus_not_retrieved']==['b']

def test_all_fragments_of_requirement_needed():
 r=assess(selection(['a','b']),sheet())
 assert r['coverage']==1 and r['proposed_sufficiency']=='SUFFICIENT_PROPOSED'

def test_corpus_gap_prevents_sufficiency_despite_full_recall():
 s=sheet();s['corpus_answerability']='partial_proposed'
 assert assess(selection(['a','b']),s)['proposed_sufficiency']=='PARTIAL_PROPOSED'

def test_absence_not_rewarded_with_vacuous_full_coverage():
 s=sheet();s['requirements']=[];s['corpus_answerability']='not_identified_in_review'
 r=assess(selection([]),s)
 assert r['coverage'] is None and r['proposed_sufficiency']=='NO_SUPPORT_IDENTIFIED'

@pytest.mark.parametrize('ids',[['a'],['a','a'],['a','c','d']])
def test_deterministic_unique_fragment_metrics(ids):
 assert assess(selection(ids),sheet())==assess(selection(ids),sheet())
 assert assess(selection(ids),sheet())['fragments']==len(set(ids))

def test_source_drift_rejected_without_running_experiment():
 with pytest.raises(ValueError,match='Fuente cambiada'):
  evaluate(LexicalSearch([chunk()]),SimpleNamespace(documents=[]),dict(source_hashes={'x':'sha'}))

@pytest.mark.parametrize('field',['answerability_gaps','reasoning_requirements'])
def test_open_item_blocks_sufficiency_even_if_corpus_marked_complete(field):
 s=sheet();s[field]=[dict(id='pending',status='open')]
 r=assess(selection(['a','b']),s)
 assert r['coverage']==1 and r['proposed_sufficiency']=='PARTIAL_PROPOSED'
 assert r['unresolved_answerability_items']==['pending']
 assert not r['reasoning_verified_automatically']

@pytest.mark.parametrize('role',['support_candidate','exclusion_candidate','conditional_candidate'])
def test_role_coverage_is_documentary_not_option_validation(role):
 s=sheet();s['requirements'][0]['evidence_role']=role
 r=assess(selection(['a','b']),s)
 assert r['role_coverage'][role]==dict(required=1,covered=1)
 assert r['documentary_coverage_only']

def test_invalid_review_status_rejected():
 s=sheet();s['answerability_gaps']=[dict(id='x',status='automatic_truth')]
 with pytest.raises(ValueError):assess(selection(['a','b']),s)

def test_synthetic_open_gaps_block_sufficiency_despite_complete_documentary_coverage():
 # Invented IDs only: this fixture makes no claim about real educational sheets.
 synthetic = dict(
  requirements=[dict(id=f'requirement-{i}', chunk_ids=[f'fragment-{i}']) for i in range(6)],
  answerability_gaps=[dict(id=f'gap-{i}', status='open') for i in range(3)],
  complementary_ids=[], secondary_ids=[], corpus_answerability='complete_proposed')
 ids = [f'fragment-{i}' for i in range(6)]
 pending = assess(selection(ids), synthetic)
 assert pending['coverage'] == 1
 assert pending['proposed_sufficiency'] == 'PARTIAL_PROPOSED'
 assert pending['unresolved_answerability_items'] == [f'gap-{i}' for i in range(3)]
 assert pending['documentary_coverage_only'] is True
 assert pending['reasoning_verified_automatically'] is False
 reviewed = deepcopy(synthetic)
 for gap in reviewed['answerability_gaps']:
  gap['status'] = 'resolved_by_review'
 complete = assess(selection(ids), reviewed)
 assert complete['coverage'] == 1
 assert complete['proposed_sufficiency'] == 'SUFFICIENT_PROPOSED'
 assert complete['unresolved_answerability_items'] == []
 assert complete['documentary_coverage_only'] is True
 assert complete['reasoning_verified_automatically'] is False
 incomplete = assess(selection(ids[:-1]), reviewed)
 assert incomplete['coverage'] == pytest.approx(5 / 6)
 assert incomplete['omitted_requirements'] == ['requirement-5']
 assert incomplete['present_in_corpus_not_retrieved'] == ['fragment-5']
 assert incomplete['proposed_sufficiency'] == 'PARTIAL_PROPOSED'


@pytest.mark.parametrize('authorization', [None, '', 'true'])
def test_internal_audit_requires_explicit_authorization_before_read(monkeypatch, authorization):
 from pathlib import Path
 if authorization is None:
  monkeypatch.delenv('PAIMON_AUDIT_EVIDENCE_LABELS', raising=False)
 else:
  monkeypatch.setenv('PAIMON_AUDIT_EVIDENCE_LABELS', authorization)
 def forbidden_read(*args, **kwargs):
  raise AssertionError('Internal JSON must not be read without specific authorization')
 monkeypatch.setattr(Path, 'read_text', forbidden_read)
 with pytest.raises(pytest.skip.Exception, match='Auditoría interna omitida'):
  test_only_target_sheet_has_new_schema_and_remains_pending()


def test_only_target_sheet_has_new_schema_and_remains_pending():
 import os
 # Specific operator opt-in, not a general test/CI flag. Guard before any file access.
 if os.environ.get('PAIMON_AUDIT_EVIDENCE_LABELS') != 'authorized-local-review':
  pytest.skip('Auditoría interna omitida: requiere autorización específica del responsable')
 import json
 from pathlib import Path
 labels=json.loads((Path(__file__).parents[2]/'docs/operations/evidence-labels-v1.json').read_text())
 target=next(s for s in labels['sheets'] if s['case_id']=='raid-enumeration')
 assert target['review_status']=='CODEX_PROPOSAL_PENDING_HUMAN_REVIEW'
 assert len(target['requirements'])==6 and len(target['answerability_gaps'])==3
 assert all('answerability_gaps' not in s and 'reasoning_requirements' not in s for s in labels['sheets'] if s is not target)
 allids=[i for r in target['requirements'] for i in r['chunk_ids']]
 r=assess(selection(allids),target)
 assert r['coverage']==1 and r['proposed_sufficiency']=='PARTIAL_PROPOSED'
