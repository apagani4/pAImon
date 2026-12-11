"""Experimento de secciones con datos sintéticos, sin red ni producción."""
import socket
from dataclasses import replace
import pytest
from app.content.section_experiment import experiment
from app.content.search import LexicalSearch
from app.content.importer import EXCLUSIONS
from app.content.tutor import prepare_tutor_context
from test_tutor import chunk

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError('Network prohibited')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)

def source():
    return [chunk(str(i), 'alternativa tema '+str(i), ordinal=i, document_id='doc',
                  relative_path='doc.md', heading_path=('Tema', 'Alternatives', str(i))) for i in range(12)]

@pytest.mark.parametrize('strategy', ['A','B','C'])
def test_bounds_provenance_repeatability(strategy):
    chunks=source(); index=LexicalSearch(chunks)
    result=experiment(index,'tema alternativa',ra='RA4',language='ca',strategy=strategy)
    assert result==experiment(index,'tema alternativa',ra='RA4',language='ca',strategy=strategy)
    assert len(result['units'])<=3 and result['characters']<=16000
    ids=[i for u in result['units'] for i in u]
    assert len(ids)==len(set(ids))==result['original_fragments']
    for unit in result['units']:
        assert len(unit)<=4
        if len(unit)>1:
            members=[index.get_chunk(i) for i in unit]
            assert sum(len(c.text) for c in members)<=1800
            assert max(c.ordinal for c in members)-min(c.ordinal for c in members)<=6
            assert all(len(c.text)<=600 for c in members)
    assert {p['chunk_id'] for p in result['passages']}<= {c.id for c in chunks}
    assert all(p['citation_id'].startswith('src-') and p['ra']=='RA4' for p in result['passages'])

def test_baseline_matches_tutor_and_grouping_extends_sections():
    index=LexicalSearch(source())
    _,context=prepare_tutor_context(index,'alternativa',course_code='IC10',module_code='0226',ra='RA4',language='ca')
    a=experiment(index,'alternativa',ra='RA4',language='ca',strategy='A')
    assert {p['chunk_id'] for p in a['passages']}=={p.chunk_id for p in context.passages}
    c=experiment(index,'alternativa',ra='RA4',language='ca',strategy='C')
    assert c['original_fragments']>a['original_fragments']

def test_different_subtrees_large_sections_and_other_documents_not_grouped():
    chunks=[chunk('a','tema '+ 'x'*700, heading_path=('X','A')),
            chunk('b','tema text',heading_path=('X','B')),
            chunk('c','tema altre',heading_path=('Y','C'))]
    r=experiment(LexicalSearch(chunks),'tema',ra='RA4',language='es',strategy='C')
    assert all(len(u)==1 for u in r['units'])

@pytest.mark.parametrize('strategy',['A','B','C'])
def test_budget_empty_and_exclusions(strategy):
    chunks=source()+[replace(source()[0],id='outside',learning_outcome_code='RA3')]
    chunks += [replace(source()[0],id='excluded'+str(i),relative_path=name) for i,name in enumerate(EXCLUSIONS)]
    index=LexicalSearch(chunks)
    r=experiment(index,'alternativa',ra='RA4',language='ca',strategy=strategy,max_chars=4500)
    assert r['characters']<=4500
    assert all(p['chunk_id'] not in {'outside','excluded0','excluded1'} for p in r['passages'])
    assert experiment(index,'zzzmissing',ra='RA4',language='ca',strategy=strategy)['original_fragments']==0

def test_diversity_rejects_second_window_of_same_heading():
    chunks=[chunk(str(i),'tema finestra '+str(i),ordinal=i,document_id='doc',relative_path='d.md',heading_path=('X','Y')) for i in range(5)]
    r=experiment(LexicalSearch(chunks),'tema',ra='RA4',language='ca',strategy='B')
    assert r['original_fragments']==1
