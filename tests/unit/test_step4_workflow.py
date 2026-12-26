"""Keep individual tasks and complete synthesis on the same Step 4 sequence."""

from unittest.mock import Mock

from app.services.pipeline_state_manager.definitions import WORKFLOW_DEFINITION
from app.services.pipeline_state_manager.dispatch import SUBSTEP_DISPATCH
from app.services.step4_synthesis import step4_synthesis_service as service
from app.utils.seed_step4_prompts import SIDECAR_DIR, check_variables, parse_sidecar


def test_workflow_dispatch_matches_synthesis():
    stages = [
        'step4_provisions', 'step4_precedents', 'step4_qc',
        'step4_rich_analysis', 'step4_phase3', 'step4_phase4',
    ]
    for registry in (service.SUBSTEP_RUNNERS, WORKFLOW_DEFINITION, SUBSTEP_DISPATCH):
        assert [key for key in registry if key.startswith('step4_')] == stages
    assert WORKFLOW_DEFINITION['step4_rich_analysis'].prerequisites == ['step4_qc']
    assert WORKFLOW_DEFINITION['step4_phase3'].prerequisites == ['step4_rich_analysis']
    assert 'error' in service.run_step4_substep(8, 'step4_transformation')


def test_complete_synthesis_proceeds_from_board_answers_to_rich_analysis(monkeypatch):
    monkeypatch.setattr(service, 'Document', Mock())
    monkeypatch.setattr(service, 'get_llm_client', lambda: object())
    calls = []
    for name, _, _ in service.SUBSTEP_RUNNERS.values():
        def stage(*args, _name=name):
            calls.append(_name)
            return {}

        monkeypatch.setattr(service, name, stage)
    result = service.run_step4_synthesis(8, skip_clear=True)
    assert result.success, result.error
    assert result.stages_completed == [
        'PROVISIONS', 'PRECEDENTS', 'QC', 'RICH_ANALYSIS', 'PHASE3', 'PHASE4',
    ]
    assert calls == [value[0] for value in service.SUBSTEP_RUNNERS.values()]
    assert result.narrative_complete
    assert 'transformation_type' not in result.to_dict()


def test_insights_use_the_board_resolution_without_a_case_classification():
    assert not (SIDECAR_DIR / 'step4_transformation.md').exists()
    path = SIDECAR_DIR / 'step4_narrative_insights.md'
    metadata, prompt = parse_sidecar(path)
    check_variables(path, metadata, prompt)
    assert {'conflicts_desc', 'resolution_desc', 'principles_desc'} <= metadata['variable_builders'].keys()
    assert 'transformation_type' not in metadata['variable_builders']
