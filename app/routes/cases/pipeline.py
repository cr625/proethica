"""Pipeline view routes -- per-case extraction pipeline dashboard.

Phase 1: Read-only status display (15 substeps).
Phase 2: Execution controls (Run single substep, Run All).
Phase 3: Interactive mode (pause after each substep for review).
Phase 5: Rollback and re-extraction (cascade clearing + re-run).
"""

from flask import render_template, jsonify, request
from app.models import Document
from app.models.pipeline_run import PipelineRun, PIPELINE_STATUS
from app.services.pipeline_state_manager import PipelineStateManager, WORKFLOW_DEFINITION
from app.services.pipeline_state_manager.active_runs import find_active_run, lock_case_for_dispatch
from app.routes.pipeline_dispatch import active_run_conflict, dispatch_response
from app.services.pipeline_state_manager.dispatch import SUBSTEP_DISPATCH
from app.utils.environment_auth import auth_required_for_llm
from app import db
import logging

logger = logging.getLogger(__name__)

# Step 4 substeps that were part of the monolithic run_step4_task.
# Now empty -- all Step 4 substeps are individually dispatchable.
STEP4_MONOLITHIC = set()


def _get_active_run(case_id):
    run, retired = find_active_run(case_id)
    if retired:
        db.session.commit()
    return run


def _build_pipeline_response(case_id):
    """Build pipeline state with display rows and active run overlay."""
    manager = PipelineStateManager()
    state = manager.get_pipeline_state(case_id)
    state_dict = state.to_display_dict()

    active_run = _get_active_run(case_id)
    if active_run:
        state_dict['active_run'] = active_run.to_dict()
    else:
        state_dict['active_run'] = None

    return state_dict


def _find_next_substep(case_id):
    """Find the next incomplete, startable substep for interactive dispatch.

    Walks WORKFLOW_DEFINITION in order, skipping complete steps.
    Returns the substep name or None if all steps are complete.
    """
    manager = PipelineStateManager()
    state = manager.get_pipeline_state(case_id)

    for step_name in WORKFLOW_DEFINITION:
        if state.is_complete(step_name):
            continue
        if step_name not in SUBSTEP_DISPATCH:
            continue
        if state.can_start(step_name):
            return step_name

    return None


def register_pipeline_routes(bp):
    """Register pipeline routes on the cases blueprint."""

    @bp.route('/<int:case_id>/pipeline')
    def case_pipeline(case_id):
        """Per-case pipeline dashboard with execution controls."""
        case = Document.query.get_or_404(case_id)
        pipeline_state = _build_pipeline_response(case_id)
        return render_template(
            'cases/pipeline.html',
            case=case,
            pipeline_state=pipeline_state,
            substep_dispatch=SUBSTEP_DISPATCH,
        )

    @bp.route('/<int:case_id>/pipeline/status')
    def case_pipeline_status(case_id):
        """API endpoint for AJAX status polling. Returns PSM state + active run."""
        Document.query.get_or_404(case_id)
        return jsonify(_build_pipeline_response(case_id))

    @bp.route('/<int:case_id>/pipeline/run', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_run(case_id):
        """Dispatch a single substep extraction via Celery.

        Request body: {"substep": "pass1_facts"}
        Returns: {"run_id": N, "task_id": "...", "substep": "..."}
        """
        Document.query.get_or_404(case_id)
        data = request.get_json(silent=True) or {}
        substep = data.get('substep', '').strip()

        # Validate substep
        if substep not in WORKFLOW_DEFINITION:
            return jsonify({'error': f'Unknown substep: {substep}'}), 400

        if substep not in SUBSTEP_DISPATCH:
            return jsonify({'error': f'Substep {substep} is not dispatchable'}), 400

        active = lock_case_for_dispatch(case_id)
        if active:
            return active_run_conflict(active)

        # Check prerequisites (server-side enforcement)
        manager = PipelineStateManager()
        state = manager.get_pipeline_state(case_id)
        if not state.can_start(substep):
            db.session.rollback()
            blockers = state.get_blockers(substep)
            return jsonify({
                'error': 'Prerequisites not met',
                'blockers': blockers,
            }), 409

        # Create PipelineRun
        run = PipelineRun(
            case_id=case_id,
            config={'substep': substep, 'mode': 'single'},
        )
        return dispatch_response(run, substep, substep=substep)

    @bp.route('/<int:case_id>/pipeline/run-all', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_run_all(case_id):
        """Dispatch full pipeline via Celery. Supports automated and interactive modes.

        Request body (all optional):
            mode: 'run_all' (default, automated) or 'interactive' (pause after each)
            include_step4: bool (default True)
            commit_to_ontserve: bool (default True)

        Interactive mode dispatches one substep at a time; after each completes
        the run enters WAITING_REVIEW. Use /pipeline/continue to advance.

        Returns: {"run_id": N, "task_id": "...", "mode": "..."}
        """
        Document.query.get_or_404(case_id)

        active = lock_case_for_dispatch(case_id)
        if active:
            return active_run_conflict(active)

        data = request.get_json(silent=True) or {}
        mode = data.get('mode', 'run_all')
        if mode not in ('run_all', 'interactive'):
            db.session.rollback()
            return jsonify({'error': f'Invalid mode: {mode}'}), 400

        config = {
            'mode': mode,
            'include_step4': data.get('include_step4', True),
            'commit_to_ontserve': data.get('commit_to_ontserve', True),
        }

        if mode == 'interactive':
            # Interactive: dispatch first available substep only
            next_substep = _find_next_substep(case_id)
            if not next_substep:
                return jsonify({'error': 'No remaining substeps to run'}), 409

            run = PipelineRun(case_id=case_id, config=config)
            return dispatch_response(run, next_substep, mode=mode, substep=next_substep)

        # Automated: dispatch full pipeline
        run = PipelineRun(case_id=case_id, config=config)
        return dispatch_response(run, 'initializing', mode=mode)

    @bp.route('/<int:case_id>/pipeline/continue', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_continue(case_id):
        """Continue an interactive pipeline run by dispatching the next substep.

        Only valid when an active run exists in WAITING_REVIEW status.
        Finds the next incomplete substep, dispatches it, and sets the run
        back to RUNNING.

        Returns: {"run_id": N, "task_id": "...", "substep": "..."}
        """
        Document.query.get_or_404(case_id)

        active = lock_case_for_dispatch(case_id)
        if not active:
            return jsonify({'error': 'No active pipeline run to continue'}), 409

        if active.status != PIPELINE_STATUS['WAITING_REVIEW']:
            return jsonify({
                'error': f'Run is not waiting for review (status: {active.status})',
            }), 409

        next_substep = _find_next_substep(case_id)
        if not next_substep:
            # All substeps complete -- mark the run as done
            active.set_status(PIPELINE_STATUS['COMPLETED'])
            db.session.commit()
            return jsonify({
                'run_id': active.id,
                'completed': True,
                'message': 'All pipeline substeps complete',
            })

        return dispatch_response(active, next_substep, substep=next_substep)

    @bp.route('/<int:case_id>/pipeline/stop', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_stop(case_id):
        """Stop an interactive pipeline run.

        Sets the run to COMPLETED (partial). The user can start a new run later.
        Only valid for runs in WAITING_REVIEW status.

        Returns: {"run_id": N, "stopped": true}
        """
        Document.query.get_or_404(case_id)

        active = lock_case_for_dispatch(case_id)
        if not active:
            return jsonify({'error': 'No active pipeline run to stop'}), 409

        if active.status != PIPELINE_STATUS['WAITING_REVIEW']:
            return jsonify({
                'error': f'Can only stop runs in review state (status: {active.status})',
            }), 409

        active.set_status(PIPELINE_STATUS['COMPLETED'])
        db.session.commit()

        logger.info(f"Stopped interactive run {active.id} for case {case_id}")
        return jsonify({
            'run_id': active.id,
            'stopped': True,
        })

    @bp.route('/<int:case_id>/pipeline/force-cancel', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_force_cancel(case_id):
        """Force-cancel a stuck RUNNING pipeline run.

        Marks the run as FAILED regardless of current status (except terminal).
        Use when a Celery worker died and the run is stuck permanently.

        Returns: {"run_id": N, "cancelled": true}
        """
        Document.query.get_or_404(case_id)

        active = lock_case_for_dispatch(case_id)
        if not active:
            return jsonify({'error': 'No active pipeline run to cancel'}), 409

        logger.warning(f"Force-cancelling run {active.id} for case {case_id} "
                       f"(was {active.status})")
        active.set_error("Force-cancelled by user", active.current_step)
        db.session.commit()

        return jsonify({
            'run_id': active.id,
            'cancelled': True,
        })

    @bp.route('/<int:case_id>/pipeline/rerun-preview')
    def case_pipeline_rerun_preview(case_id):
        """Preview what cascade clearing would affect for a substep re-run.

        Query param: substep (required)
        Returns cascade preview data for a confirmation dialog.
        """
        Document.query.get_or_404(case_id)
        substep = request.args.get('substep', '').strip()

        if not substep:
            return jsonify({'error': 'substep parameter required'}), 400

        from app.services.cascade_clearing_service import get_cascade_preview
        preview = get_cascade_preview(substep)

        if 'error' in preview:
            return jsonify(preview), 400

        return jsonify(preview)

    @bp.route('/<int:case_id>/pipeline/rerun', methods=['POST'])
    @auth_required_for_llm
    def case_pipeline_rerun(case_id):
        """Clear downstream data and re-run a substep.

        Request body: {"substep": "pass1_facts"}

        Performs cascade clearing (deletes downstream artifacts), then
        dispatches the substep for re-extraction via Celery.

        Returns: {"run_id": N, "task_id": "...", "substep": "...", "cleared": {...}}
        """
        Document.query.get_or_404(case_id)
        data = request.get_json(silent=True) or {}
        substep = data.get('substep', '').strip()

        if substep not in WORKFLOW_DEFINITION:
            return jsonify({'error': f'Unknown substep: {substep}'}), 400

        if substep not in SUBSTEP_DISPATCH:
            return jsonify({'error': f'Substep {substep} is not dispatchable'}), 400

        active = lock_case_for_dispatch(case_id)
        if active:
            return active_run_conflict(active)

        # Execute cascade clearing (no commit -- bundled with PipelineRun creation)
        from app.services.cascade_clearing_service import clear_cascade
        clear_stats = clear_cascade(case_id, substep)

        if 'error' in clear_stats:
            db.session.rollback()
            return jsonify(clear_stats), 500

        run = PipelineRun(
            case_id=case_id,
            config={'substep': substep, 'mode': 'single', 'rerun': True},
        )
        return dispatch_response(run, substep, substep=substep, cleared=clear_stats)
