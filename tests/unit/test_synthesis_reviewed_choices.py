from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import pytest
from app.services.reviewed_choices import narrative_for_display, response_digest, with_reviewed_choices


def resolve(points, rows, prompt_id=11):
    return with_reviewed_choices(points, rows, prompt_id)


def pair():
    point = dict(focus_id="DP1", decision_question="How should the plan be assessed?",
                 options=[dict(description=t, is_board_choice=i == 0)
                          for i, t in enumerate(["Delegate", "Assess", "Decline"])])
    row = SimpleNamespace(rdf_json_ld=deepcopy(point), is_selected=True, is_published=True,
                          provenance_metadata={"board_choice_review": {"decisions": 11, "narrative": 16}})
    row.rdf_json_ld["options"][0]["is_board_choice"] = False
    return point, row


def test_no_choice_preserves_alternatives_and_source():
    point, row = pair()
    original = deepcopy(point)
    assert resolve([point], [row]) == [row.rdf_json_ld]
    assert point == original


def test_explicit_choice():
    point, row = pair()
    row.rdf_json_ld["options"][2]["is_board_choice"] = True
    assert resolve([point], [row]) == [row.rdf_json_ld]


@pytest.mark.parametrize("field", ["is_published", "is_selected"])
def test_ineligible_row(field):
    point, row = pair()
    setattr(row, field, False)
    assert resolve([point], [row]) == [point]


def test_ambiguous_or_changed_alternatives():
    point, row = pair()
    assert resolve([point], [row, row]) == [point]
    assert resolve([point, point], [row]) == [point, point]
    row.rdf_json_ld["options"].reverse()
    assert resolve([point], [row]) == [point]


def test_missing_flag():
    point, row = pair()
    del row.rdf_json_ld["options"][1]["is_board_choice"]
    assert resolve([point], [row]) == [point]


@pytest.mark.parametrize("field", ["decision_question", "focus_id"])
def test_different_decision(field):
    point, row = pair()
    row.rdf_json_ld[field] = "Other"
    assert resolve([point], [row]) == [point]


def test_invalid_choice_flags():
    point, row = pair()
    for flag in ("false", 1, None):
        row.rdf_json_ld["options"][1]["is_board_choice"] = flag
        assert resolve([point], [row]) == [point]
    for opt in row.rdf_json_ld["options"]:
        opt["is_board_choice"] = True
    assert resolve([point], [row]) == [point]


@pytest.mark.parametrize("metadata", [None, {}, {"board_choice_review": {"decisions": 12}},
                                      {"board_choice_review": {"decisions": "11"}}])
def test_unrelated_or_unreviewed_response(metadata):
    point, row = pair()
    row.is_reviewed = True
    row.rdf_json_ld["options"][2]["is_board_choice"] = True
    row.provenance_metadata = metadata
    assert resolve([point], [row]) == [point]


def test_new_response_does_not_inherit_a_previous_selection():
    point, row = pair()
    assert resolve([point], [row], 12) == [point]


def test_narrative_uses_the_reviewed_labels_and_preserves_the_response():
    point, row = pair()
    for opt in row.rdf_json_ld["options"]:
        opt["label"] = opt["description"]
    moment = dict(decision_id="DP1", question=point["decision_question"], board_choice="Assess",
                  options=[dict(label=o["label"], is_board_choice=i == 1)
                           for i, o in enumerate(row.rdf_json_ld["options"])])
    original = deepcopy(moment)
    result, = with_reviewed_choices([moment], [row], 16, moment=True)
    assert result["board_choice"] is None
    assert not any(o["is_board_choice"] for o in result["options"])
    assert moment == original
    assert with_reviewed_choices([moment], [row], 11, moment=True) == [moment]
    row.rdf_json_ld["options"][2]["is_board_choice"] = True
    result, = with_reviewed_choices([moment], [row], 16, moment=True)
    assert result["board_choice"] == "Decline"
    moment["options"].reverse()
    assert with_reviewed_choices([moment], [row], 16, moment=True) == [moment]


def test_published_explicit_absence_supersedes_preliminary_badge():
    point, row = pair()
    row.provenance_metadata = {}
    original = deepcopy(point)
    result, = resolve([point], [row])
    assert result == row.rdf_json_ld
    assert point == original
    assert resolve([point], [row, row]) == [point]
    row.rdf_json_ld["options"].reverse()
    assert resolve([point], [row]) == [point]


@pytest.mark.parametrize("field", ["is_selected", "is_published"])
def test_unpublished_or_rejected_absence_is_ignored(field):
    point, row = pair()
    row.provenance_metadata = None
    setattr(row, field, False)
    assert resolve([point], [row]) == [point]


@pytest.mark.parametrize("missing", [None, 0, "false"])
def test_unconfirmed_absence_keeps_original(missing):
    point, row = pair()
    row.provenance_metadata = None
    row.rdf_json_ld["options"][2]["is_board_choice"] = missing
    assert resolve([point], [row]) == [point]
    del row.rdf_json_ld["options"][2]["is_board_choice"]
    assert resolve([point], [row]) == [point]



def test_unreviewed_narrative_is_unchanged():
    point, row = pair()
    row.provenance_metadata = {}
    for opt in row.rdf_json_ld["options"]:
        opt["label"] = opt["description"]
    moment = dict(decision_id="DP1", question=point["decision_question"], board_choice="Assess",
                  options=[dict(label=o["label"], is_board_choice=i == 1)
                           for i, o in enumerate(row.rdf_json_ld["options"])])
    assert with_reviewed_choices([moment], [row], 16, moment=True) == [moment]


def test_ambiguous_preliminary_badges_are_unchanged():
    point, row = pair()
    row.provenance_metadata = {}
    point["options"][1]["is_board_choice"] = True
    assert resolve([point], [row]) == [point]


def edited_pair():
    point, row = pair()
    moment = dict(decision_id='DP1', question=point['decision_question'],
                  options=[dict(label=o['description']) for o in point['options']],
                  competing_obligations=['Unrelated duty'])
    row.provenance_metadata = {'board_text_review': {
        k: {'id': prompt_id, 'sha256': response_digest(source)}
        for k, prompt_id, source in [('decisions', 11, point), ('narrative', 16, moment)]
    }}
    row.rdf_json_ld.update(
        description='Review of the plans', decision_question='May the engineer review the plans?',
        role_label='City engineer', role_uri='case#city_engineer',
        toulmin={'claim': 'Review was permissible.', 'data_summary': 'The engineer left the firm.'},
        options=[dict(label='Review', description='Review the plans.', is_board_choice=True),
                 dict(label='Recuse', description='Recuse from review.', is_board_choice=False)])
    return point, row, moment


def test_corrected_question_and_changed_number_of_options_reach_both_views():
    point, row, moment = edited_pair()
    originals = deepcopy([point, row, moment])
    card, = resolve([point], [row])
    result, = with_reviewed_choices([moment], [row], 16, moment=True)
    assert card == row.rdf_json_ld
    assert result['question'] == card['decision_question']
    assert result['board_choice'] == 'Review'
    assert result['competing_obligations'] == []
    assert [o['label'] for o in result['options']] == ['Review', 'Recuse']
    card['options'].clear()
    assert originals == [point, row, moment]


@pytest.mark.parametrize('damage', ['source', 'prompt', 'duplicates', 'unpublished', 'deselected',
                                    'malformed', 'ambiguous', 'second_focus', 'missing_claim'])
def test_display_requires_exact_source_and_one_valid_published_record(damage):
    point, row, moment = edited_pair()
    rows, points, prompt = [row], [point], 11
    if damage == 'source':
        point['options'].reverse()
    if damage == 'prompt':
        prompt = 12
    if damage == 'duplicates':
        rows.append(row)
    if damage == 'unpublished':
        row.is_published = False
    if damage == 'deselected':
        row.is_selected = False
    if damage == 'malformed':
        row.rdf_json_ld['options'][0]['is_board_choice'] = 'true'
    if damage == 'ambiguous':
        row.rdf_json_ld['options'][1]['is_board_choice'] = True
    if damage == 'second_focus':
        points.append(dict(point, decision_question='A different question?'))
    if damage == 'missing_claim':
        del row.rdf_json_ld['toulmin']['claim']
    assert resolve(points, rows, prompt) == points
    moment['description'] = 'Updated source'
    assert with_reviewed_choices([moment], rows, 16, moment=True) == [moment]


@pytest.mark.parametrize('as_string', [False, True])
def test_narrative_edits_are_bound_to_the_original_response(as_string):
    conflicts = [dict(conflict_id=k, description=k) for k in ['first', 'second']]
    raw = json.dumps(dict(narrative_elements=dict(conflicts=conflicts),
                          scenario_seeds=dict(opening_context='Prior opening')))
    edit = dict(id=16, case_id=1, sha256=sha256(raw.encode()).hexdigest(),
                opening_context='Four situations', conflicts={
                    'first': dict(conflict_id='first', description='Prior employment')})
    summary = {'reviewed_narrative': edit}
    prompt = SimpleNamespace(id=16, case_id=1, raw_response=raw,
                             results_summary=json.dumps(summary) if as_string else summary)
    result = narrative_for_display(prompt)
    assert result['narrative_elements']['conflicts'] == [edit['conflicts']['first'], conflicts[1]]
    assert result['scenario_seeds']['opening_context'] == 'Four situations'
    assert prompt.raw_response == raw
    prompt.case_id = 2
    assert narrative_for_display(prompt) == json.loads(raw)
    prompt.case_id = 1
    prompt.raw_response += ' '
    assert narrative_for_display(prompt) == json.loads(raw)
    prompt.results_summary = 'invalid'
    assert narrative_for_display(prompt) == json.loads(raw)
