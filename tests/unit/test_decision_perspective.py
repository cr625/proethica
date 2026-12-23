import hashlib
import json

from bs4 import BeautifulSoup
from flask import Flask, render_template

from app.services import decision_perspective as service


def test_narrative_preview_requires_matching_review_and_board_text(tmp_path, monkeypatch):
    monkeypatch.setattr(service, '_DIRECTORY', tmp_path / 'decision-perspective')
    root = tmp_path / 'narrative'
    root.mkdir()
    board = ['First finding', 'Second finding']
    review = dict(case_id='111', ber='15-2', source_sha256='source', questions_sha256='questions',
                  decisions=[dict(links=['DP1', 'DP2'])], other_perspective=dict(links=['DP3']))
    trial = dict(review, conclusion_sha256=hashlib.sha256('\n'.join(board).encode()).hexdigest(),
                 moments=[dict(arguments=['a', 'b'])],
                 arguments={'a': dict(analyses=['DP1']), 'b': dict(analyses=['DP2'])},
                 open_issues={'DP3': 'Unresolved'})
    path = root / '111.json'
    assert service.narrative_preview(review, board) is None
    path.write_text(json.dumps(trial))
    assert service.narrative_preview(review, board) is None
    assert service.narrative_preview(review, board, include_draft=True) == trial
    assert service.narrative_preview(review, board[::-1], include_draft=True) is None
    trial['status'] = 'reviewed'
    path.write_text(json.dumps(trial))
    assert service.narrative_preview(review, board) == trial
    assert service.narrative_preview(None, board) is None
    assert service.narrative_preview(review, board[::-1]) is None
    for field in ('source_sha256', 'questions_sha256', 'ber', 'case_id'):
        assert service.narrative_preview(dict(review, **{field: '12'}), board) is None
    for invalid in (dict(moments=[dict(arguments=['a', 'a'])]),
                    dict(open_issues={}), dict(open_issues={'DP2': 'Duplicate'})):
        path.write_text(json.dumps(dict(trial, **invalid)))
        assert service.narrative_preview(review, board) is None


def test_reviewed_decisions_group_without_losing_arguments(tmp_path, monkeypatch):
    monkeypatch.setattr(service, '_DIRECTORY', tmp_path)
    original = [dict(focus_id=f'DP{i}', decision_question=f'Did L choose {i}?',
                     options=[dict(description='Act', is_board_choice=True)],
                     toulmin=dict(claim=f'Claim {i}')) for i in (1, 2, 3)]
    sha = hashlib.sha256(json.dumps({d['focus_id']: d['decision_question'] for d in original},
                                    sort_keys=True).encode()).hexdigest()
    row = dict(case_id='7', status='reviewed', questions_sha256=sha,
               decisions=[dict(question='What will you do?', options=['Ask', 'Decline'],
                               links=['DP2', 'DP1'])],
               other_perspective=dict(links=['DP3']))
    path = tmp_path / '7.json'
    path.write_text(json.dumps(row))
    data = service.reviewed_perspective(7, original)
    assert data['decisions'][0]['analyses'] == [original[1], original[0]]
    with Flask('app').app_context():
        html = render_template('scenario_pipeline/_decision_perspective.html',
                               perspective=data, case=dict(id=7))
    soup = BeautifulSoup(html, 'html.parser')
    assert len(soup.select('input[type=radio]')) == 2
    assert not soup.select('input[checked], details[open]')
    assert {c.get_text() for c in soup.select('.dp-toulmin-claim p')} == {'Claim 1', 'Claim 2', 'Claim 3'}
    assert len(soup.select('.dp-option-chosen')) == 3
    assert len(soup.select('.choice-other .dp-card')) == 1
    assert not service.reviewed_perspective(8, original)
    assert not service.reviewed_perspective(7, original[:-1])
    assert not service.reviewed_perspective(7, original + [original[0]])
    assert not service.reviewed_perspective(7, [dict(d, decision_question='New?') for d in original])
    row['other_perspective']['links'] = ['DP2']
    path.write_text(json.dumps(row))
    assert not service.reviewed_perspective(7, original)
    path.write_text('{')
    assert not service.reviewed_perspective(7, original)
