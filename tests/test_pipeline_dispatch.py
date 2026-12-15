"""
Tests for pipeline dispatch.

Validates:
- All Step 4 substeps are individually dispatchable (SUBSTEP_DISPATCH)
- STEP4_MONOLITHIC is empty
- Stuck RUNNING run detection
- Force-cancel endpoint
- SUBSTEP_RUNNERS mapping in synthesis service
- run_step4_substep routing
- CSRF protection for individual case operations
"""

import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta


# --- Dispatch table structural tests ---

class TestDispatchTables:
    """Validate SUBSTEP_DISPATCH and STEP4_MONOLITHIC structure."""

    def test_step4_monolithic_is_empty(self):
        from app.routes.cases.pipeline import STEP4_MONOLITHIC
        assert STEP4_MONOLITHIC == set()

    def test_all_workflow_steps_are_dispatchable(self):
        from app.routes.cases.pipeline import SUBSTEP_DISPATCH
        from app.services.pipeline_state_manager import WORKFLOW_DEFINITION
        for step_name in WORKFLOW_DEFINITION:
            assert step_name in SUBSTEP_DISPATCH, f"{step_name} not in SUBSTEP_DISPATCH"

    def test_step4_substeps_use_substep_task(self):
        """All Step 4 substeps should use run_step4_substep_task."""
        from app.routes.cases.pipeline import SUBSTEP_DISPATCH
        step4_substeps = [
            'step4_provisions', 'step4_precedents', 'step4_qc',
            'step4_transformation', 'step4_rich_analysis',
            'step4_phase3', 'step4_phase4',
        ]
        for name in step4_substeps:
            task_name, kwargs = SUBSTEP_DISPATCH[name]
            assert task_name == 'run_step4_substep_task', \
                f"{name} uses {task_name} instead of run_step4_substep_task"
            assert kwargs.get('substep') == name, \
                f"{name} kwargs substep={kwargs.get('substep')}"

    def test_dispatch_count_matches_workflow(self):
        from app.routes.cases.pipeline import SUBSTEP_DISPATCH
        from app.services.pipeline_state_manager import WORKFLOW_DEFINITION
        assert len(SUBSTEP_DISPATCH) == len(WORKFLOW_DEFINITION)

    def test_no_stale_dispatch_entries(self):
        """Every SUBSTEP_DISPATCH key must exist in WORKFLOW_DEFINITION."""
        from app.routes.cases.pipeline import SUBSTEP_DISPATCH
        from app.services.pipeline_state_manager import WORKFLOW_DEFINITION
        for step_name in SUBSTEP_DISPATCH:
            assert step_name in WORKFLOW_DEFINITION, \
                f"{step_name} in SUBSTEP_DISPATCH but not in WORKFLOW_DEFINITION"

    def test_saved_substep_resolves_registered_task(self):
        from types import SimpleNamespace
        from app.services.pipeline_state_manager.dispatch import dispatch_signature
        signature = dispatch_signature(SimpleNamespace(id=12, current_step='step4_qc'))
        assert signature.task == 'proethica.tasks.run_step4_substep'
        assert signature.args == (12,)
        assert signature.kwargs == {'substep': 'step4_qc'}


# --- Synthesis service substep routing tests ---

class TestSubstepRunners:
    """Validate SUBSTEP_RUNNERS mapping and run_step4_substep routing."""

    def test_all_step4_substeps_have_runners(self):
        from app.services.step4_synthesis.step4_synthesis_service import SUBSTEP_RUNNERS
        expected = {
            'step4_provisions', 'step4_precedents', 'step4_qc',
            'step4_transformation', 'step4_rich_analysis',
            'step4_phase3', 'step4_phase4',
        }
        assert set(SUBSTEP_RUNNERS.keys()) == expected

    def test_runner_functions_exist(self):
        """Each runner function name in SUBSTEP_RUNNERS must exist as a module-level function."""
        import app.services.step4_synthesis.step4_synthesis_service as mod
        from app.services.step4_synthesis.step4_synthesis_service import SUBSTEP_RUNNERS
        for substep, (func_name, _, _) in SUBSTEP_RUNNERS.items():
            assert hasattr(mod, func_name), \
                f"Function {func_name} not found for {substep}"

    def test_run_step4_substep_rejects_unknown(self):
        from app.services.step4_synthesis.step4_synthesis_service import run_step4_substep
        result = run_step4_substep(case_id=999, substep='step4_nonexistent')
        assert 'error' in result
        assert 'Unknown' in result['error']


# --- Stuck RUNNING detection tests ---

class TestStuckRunningDetection:
    """Test auto-fail of stuck RUNNING runs in _get_active_run."""

    def _make_mock_run(self, status, updated_at):
        run = MagicMock()
        run.status = status
        run.updated_at = updated_at
        run.created_at = updated_at
        run.id = 42
        return run

    def _set_rows(self, model, *runs):
        ordered = model.query.filter.return_value.order_by.return_value
        ordered.with_for_update.return_value.populate_existing.return_value.all.return_value = runs

    @patch('app.routes.cases.pipeline.db')
    @patch('app.services.pipeline_state_manager.active_runs.PipelineRun')
    def test_running_under_threshold_not_failed(self, mock_model, mock_db):
        """RUNNING run updated 1 hour ago should NOT be auto-failed."""
        from app.routes.cases.pipeline import _get_active_run
        from app.models.pipeline_run import PIPELINE_STATUS

        recent = datetime.utcnow() - timedelta(hours=1)
        run = self._make_mock_run(PIPELINE_STATUS['RUNNING'], recent)
        self._set_rows(mock_model, run)

        result = _get_active_run(case_id=1)
        assert result is run
        run.set_error.assert_not_called()

    @patch('app.routes.cases.pipeline.db')
    @patch('app.services.pipeline_state_manager.active_runs.PipelineRun')
    def test_running_over_threshold_auto_failed(self, mock_model, mock_db):
        """RUNNING run updated 3 hours ago should be auto-failed."""
        from app.routes.cases.pipeline import _get_active_run
        from app.models.pipeline_run import PIPELINE_STATUS

        old = datetime.utcnow() - timedelta(hours=3)
        run = self._make_mock_run(PIPELINE_STATUS['RUNNING'], old)
        self._set_rows(mock_model, run)

        result = _get_active_run(case_id=1)
        assert result is None
        run.set_error.assert_called_once()
        assert 'Stuck RUNNING' in run.set_error.call_args[0][0]

    @patch('app.routes.cases.pipeline.db')
    @patch('app.services.pipeline_state_manager.active_runs.PipelineRun')
    def test_waiting_review_not_failed_within_24h(self, mock_model, mock_db):
        """WAITING_REVIEW run under 24 hours old should remain active."""
        from app.routes.cases.pipeline import _get_active_run
        from app.models.pipeline_run import PIPELINE_STATUS

        recent = datetime.utcnow() - timedelta(hours=12)
        run = self._make_mock_run(PIPELINE_STATUS['WAITING_REVIEW'], recent)
        self._set_rows(mock_model, run)

        result = _get_active_run(case_id=1)
        assert result is run
        run.set_error.assert_not_called()

    @patch('app.routes.cases.pipeline.db')
    @patch('app.services.pipeline_state_manager.active_runs.PipelineRun')
    def test_waiting_review_auto_completed_after_24h(self, mock_model, mock_db):
        """WAITING_REVIEW run older than 24 hours should be auto-completed."""
        from app.routes.cases.pipeline import _get_active_run
        from app.models.pipeline_run import PIPELINE_STATUS

        old = datetime.utcnow() - timedelta(hours=25)
        run = self._make_mock_run(PIPELINE_STATUS['WAITING_REVIEW'], old)
        self._set_rows(mock_model, run)

        result = _get_active_run(case_id=1)
        assert result is None
        run.set_error.assert_not_called()
        run.set_status.assert_called_once_with(PIPELINE_STATUS['COMPLETED'])


def test_case_pipeline_writes_require_csrf():
    from flask import url_for
    from app import create_app

    app = create_app('testing')
    app.config['WTF_CSRF_ENABLED'] = True
    client = app.test_client()
    with app.test_request_context():
        paths = [
            url_for(rule.endpoint, case_id=1)
            for rule in app.url_map.iter_rules()
            if rule.endpoint.startswith('cases.case_pipeline_') and 'POST' in rule.methods
        ]
    assert len(paths) == 6
    for path in paths:
        response = client.post(path, json={})
        assert response.status_code == 400, path
        assert b'CSRF' in response.data
