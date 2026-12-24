import hashlib
import json

from bs4 import BeautifulSoup
from flask import Flask, render_template

from app.services import decision_perspective as service


def test_narrative_without_a_practice_questionnaire(tmp_path, monkeypatch):
    practice = tmp_path / 'decision-perspective'
    monkeypatch.setattr(service, '_DIRECTORY', practice)
    for folder in (practice, tmp_path / 'narratives', tmp_path / 'narrative'):
        folder.mkdir()
    (tmp_path / 'narratives/batch-12.json').write_text(json.dumps({'135': {'source_sha256': 'src'}}))
    (tmp_path / 'narratives/initial-15.json').write_text(json.dumps({
        '135': {'source_sha256': 'src'}, '136': {'source_sha256': 'other'},
    }))
    (tmp_path / 'narratives/batch-14.json').write_text(json.dumps({'136': {'source_sha256': 'conflict'}}))
    original = [dict(focus_id='DP1', decision_question='First  question?')]
    trial = dict(case_id='135', ber='1-2', source_sha256='src', status='reviewed',
                 questions_sha256=hashlib.sha256(b'{"DP1": "First question?"}').hexdigest(),
                 conclusion_sha256=hashlib.sha256(b'Board').hexdigest(),
                 moments=[dict(arguments=['one'])], arguments={'one': dict(analyses=['DP1'])},
                 open_issues={})
    path = tmp_path / 'narrative/135.json'
    path.write_text(json.dumps(trial))

    def render(decisions=original, ber='1-2', board='Board'):
        context = service.narrative_context(135, ber, decisions)
        return service.narrative_preview(context, [board])

    assert render() == trial
    assert render(original * 2) is None
    assert render([]) is None
    assert render([dict(original[0], decision_question='Changed')]) is None
    assert render(ber='1-3') is None
    assert render(board='Changed') is None
    assert service.narrative_context(136, '1-2', original) is None
    for change in (dict(source_sha256='other'), dict(open_issues={'DP1': 'duplicate'})):
        path.write_text(json.dumps(dict(trial, **change)))
        assert render() is None
    path.write_text(json.dumps(trial))
    (practice / '135.json').write_text('{"status": "draft"}')
    assert render() == trial


def test_narrative_preview_requires_matching_review_and_board_text(tmp_path, monkeypatch):
    monkeypatch.setattr(service, '_DIRECTORY', tmp_path / 'decision-perspective')
    root = tmp_path / 'narrative'
    root.mkdir()
    board = ['First finding', 'Second finding']
    review = dict(case_id='111', ber='15-2', source_sha256='source', questions_sha256='questions',
                  decision_ids=['DP1', 'DP2', 'DP3'])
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
    shared = dict(trial, moments=[dict(arguments=['a']),
                                  dict(arguments=['b'], related_arguments=['a'])])
    path.write_text(json.dumps(shared))
    assert service.narrative_preview(review, board) == shared
    for invalid in (['missing'], ['a', 'a'], ['b'], 'a', None):
        shared['moments'][1]['related_arguments'] = invalid
        path.write_text(json.dumps(shared))
        assert service.narrative_preview(review, board) is None
    paired = dict(trial, arguments=dict(trial['arguments'], a=dict(
        analyses=['DP1'], duty=['A’s duty', 'Duty_A'], related_entities=[['B’s duty', 'Duty_B']])))
    path.write_text(json.dumps(paired))
    assert service.narrative_preview(review, board) == paired
    for invalid in (None, ['Duty_B'], [['B', '']], [['B', 'Duty_A']], [['B', 'Duty_B']] * 2):
        paired['arguments']['a']['related_entities'] = invalid
        path.write_text(json.dumps(paired))
        assert service.narrative_preview(review, board) is None
    path.write_text(json.dumps(trial))
    for field in ('source_sha256', 'questions_sha256', 'ber', 'case_id'):
        assert service.narrative_preview(dict(review, **{field: '12'}), board) is None
    for invalid in (dict(moments=[dict(arguments=['a', 'a'])]),
                    dict(open_issues={}), dict(open_issues={'DP2': 'Duplicate'})):
        path.write_text(json.dumps(dict(trial, **invalid)))
        assert service.narrative_preview(review, board) is None


def test_narrative_and_reasoning_link_each_decision_to_one_copy_of_each_argument():
    app = Flask('app')
    paths = list((service._DIRECTORY.parent / 'narrative').glob('[0-9]*.json'))
    assert paths
    with app.test_request_context():
        for path in paths:
            trial = json.loads(path.read_text())
            context = dict(case={'id': path.stem}, trial=trial, ontserve_web_url='https://example.org')
            soup = BeautifulSoup(''.join(
                render_template(f'scenario_pipeline/_{name}_preview.html', **context)
                for name in ('narrative', 'reasoning')
            ), 'html.parser')
            moments = trial['moments']
            assert len(soup.select('.case-argument')) == len(trial['arguments']), path
            for number, moment in enumerate(moments, 1):
                links = soup.select(f'#moment-{number} nav a')
                keys = moment['arguments'] + moment.get('related_arguments', [])
                assert [a['href'] for a in links] == [f'#reasoning/{key}' for key in keys], path
            for key, argument in trial['arguments'].items():
                card, = soup.find_all(id=f'argument-{key}')
                returns = [(a['href'], a.get_text(' ', strip=True)) for a in card.select('nav a')]
                assert returns == [
                    (f'#narrative/{i}', f"Decision {i} {m['title']}")
                    for i, m in enumerate(moments, 1)
                    if key in m['arguments'] + m.get('related_arguments', [])
                ], path
                assert [a['data-entity-uri'].split('#')[-1] for a in card.select('[data-entity-uri]')] == [
                    pair[1] for pair in [argument['duty']] + argument.get('related_entities', [])
                ], path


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


def test_source_reviewed_arguments_replace_earlier_cards_and_keep_limits_with_claims():
    app = Flask('app')
    example = service._DIRECTORY.parent / 'narrative' / '118.json'
    trial = json.loads(example.read_text())
    assert trial['reader_version'] == 2
    assert not trial['open_issues']
    assert {key for a in trial['arguments'].values() for key in a['analyses']} == {'DP1', 'DP2'}
    with app.test_request_context('/case/118?reader=original'):
        page = render_template('scenario_pipeline/_reasoning_preview.html',
                               case={'id': 118}, trial=trial, ontserve_web_url='https://example.org')
    soup = BeautifulSoup(page, 'html.parser')
    assert 'Ethical Arguments' in soup.h2.text
    assert not soup.select('a[href*="reader=original"], .case-open')
    for key, arg in trial['arguments'].items():
        card = soup.find(id='argument-' + key)
        assert card.aside.blockquote.text == arg['reservation']['passage']
        assert card.aside.p.text == arg['reservation']['text']
        assert [quote.text for quote in card.select('details.mb-2 blockquote')] == arg['evidence']
