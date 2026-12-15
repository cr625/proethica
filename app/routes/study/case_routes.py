"""Per-case evaluation: the _require_session guard, the stepped evaluate_case page, submit_evaluation (18 Likert + comprehension + timers), and the reveal_conclusions JSON endpoint."""
import hashlib
import logging
import os
import random
import secrets
import uuid
from datetime import datetime
from flask import Blueprint, request, render_template, redirect, url_for, flash, session, jsonify
from flask_wtf.csrf import CSRFError
from app import db
from app.models import Document
from app.models.view_utility_evaluation import (
    ValidationSession, ViewUtilityEvaluation, RetrospectiveReflection
)
from app.services.validation.synthesis_view_builder import SynthesisViewBuilder
from app.services.validation.case_assignment_service import assign_cases
from app.services.validation.likert_items import (
    NARR_ITEMS, TIMELINE_ITEMS, QC_ITEMS, DECS_ITEMS, PROV_ITEMS, OVERALL_ITEMS,
)

logger = logging.getLogger(__name__)
from app.routes.study.helpers import (
    get_participant_code,
    load_session,
    _require_session,
)


def register_case_routes(bp):
    @bp.route('/case/<int:case_id>', methods=['GET'])
    def evaluate_case(case_id):
        """Main evaluation page for a case - implements stepped flow."""
        val_session, redirect_resp = _require_session()
        if redirect_resp:
            return redirect_resp

        assigned_ids = val_session.assigned_cases or []
        if case_id not in assigned_ids:
            flash('This case is not in your assigned set.', 'warning')
            return redirect(url_for('study.index'))

        document = Document.query.get_or_404(case_id)

        view_builder = SynthesisViewBuilder()
        if not view_builder.case_has_synthesis(case_id):
            flash('This case does not have sufficient synthesis data for the study.', 'warning')
            return redirect(url_for('study.index'))

        case_facts = view_builder.get_case_facts(case_id)
        views = view_builder.get_all_views(case_id)

        existing_eval = ViewUtilityEvaluation.query.filter_by(
            session_id=val_session.id,
            case_id=case_id
        ).first()

        step = request.args.get('step', 'facts')
        # URL aliases for older step names:
        #   - 'utility'    → 'comprehension' (now the Reflection step)
        #   - 'alignment'  → 'reveal'        (alignment merged into the Wrap-up step)
        valid_steps = ['facts', 'views', 'comprehension', 'reveal']
        if step == 'utility':
            return redirect(url_for('study.evaluate_case', case_id=case_id, step='comprehension'))
        if step == 'alignment':
            return redirect(url_for('study.evaluate_case', case_id=case_id, step='reveal'))
        if step not in valid_steps:
            step = 'facts'

        # Server-side rating gates (mirror the JS pill-lock so the gate cannot
        # be bypassed by URL navigation):
        #   - Step 3 (Reflection, URL `comprehension`) requires all 15
        #     per-view utility items rated.
        #   - Step 4 (Wrap-up, URL `reveal`) requires all 18 items rated
        #     (the 15 per-view + 3 Overall items now living on Step 3).
        if step == 'comprehension':
            if not existing_eval or not existing_eval.view_ratings_complete:
                flash('Please complete the per-view ratings before continuing.', 'warning')
                return redirect(url_for('study.evaluate_case', case_id=case_id, step='views'))
        if step == 'reveal':
            if not existing_eval or not existing_eval.all_utility_items_complete:
                flash('Please complete the Overall view rating before continuing.', 'warning')
                return redirect(url_for('study.evaluate_case', case_id=case_id, step='comprehension'))

        return render_template('validation_study/case_evaluation.html',
                               document=document,
                               case_facts=case_facts,
                               views=views,
                               participant_code=val_session.participant_code,
                               session=val_session,
                               existing_eval=existing_eval,
                               current_step=step,
                               NARR_ITEMS=NARR_ITEMS,
                               TIMELINE_ITEMS=TIMELINE_ITEMS,
                               QC_ITEMS=QC_ITEMS,
                               DECS_ITEMS=DECS_ITEMS,
                               PROV_ITEMS=PROV_ITEMS,
                               OVERALL_ITEMS=OVERALL_ITEMS)
    @bp.route('/case/<int:case_id>/submit', methods=['POST'])
    def submit_evaluation(case_id):
        """Submit evaluation for a case. 18 Likert items + 4 comprehension + alignment."""
        val_session, redirect_resp = _require_session()
        if redirect_resp:
            return redirect_resp

        if val_session.study_finished:
            return redirect(url_for('study.complete'))
        if case_id not in (val_session.assigned_cases or []):
            flash('This case is not in your assigned set.', 'warning')
            return redirect(url_for('study.index'))

        try:
            evaluation = ViewUtilityEvaluation.query.filter_by(
                session_id=val_session.id,
                case_id=case_id
            ).first()

            if evaluation and evaluation.completed_at and evaluation.is_complete:
                return redirect(url_for('study.retrospective' if val_session.is_complete else 'study.index'))

            if not evaluation:
                evaluation = ViewUtilityEvaluation(
                    session_id=val_session.id,
                    case_id=case_id,
                    evaluator_id=val_session.participant_code,
                    started_at=datetime.utcnow()
                )
                db.session.add(evaluation)

            def get_int(name):
                val = request.form.get(name)
                if val is not None and val != '':
                    try:
                        return int(val)
                    except ValueError:
                        return None
                return None

            # A partial form contains the items displayed on that step.
            item_names = [item['name'] for group in (NARR_ITEMS, TIMELINE_ITEMS, QC_ITEMS, DECS_ITEMS,
                                                     PROV_ITEMS, OVERALL_ITEMS) for item in group]
            for name in [*item_names, 'attention_check_response']:
                if request.form.get(name):
                    value = get_int(name)
                    if value is None or not 1 <= value <= 7:
                        db.session.rollback()
                        flash('Choose a rating from 1 to 7.', 'warning')
                        return redirect(url_for('study.evaluate_case', case_id=case_id, step='views'))
                    setattr(evaluation, name, value)

            # Part 2': Reflection (design-utility framing).
            # All three fields are optional. The older comprehension and alignment
            # fields are still accepted by the form parser so partially
            # completed older sessions don't lose data; new sessions
            # leave them NULL.
            for name in ('refl_most_useful_view', 'refl_changes', 'refl_final'):
                if name in request.form:
                    setattr(evaluation, name, request.form[name].strip() or None)

            # Older fields: accepted but not required.
            evaluation.comp_main_tensions = request.form.get('comp_main_tensions', '').strip() or evaluation.comp_main_tensions
            evaluation.comp_relevant_provisions = request.form.get('comp_relevant_provisions', '').strip() or evaluation.comp_relevant_provisions
            evaluation.comp_decision_points = request.form.get('comp_decision_points', '').strip() or evaluation.comp_decision_points
            evaluation.comp_deliberation_factors = request.form.get('comp_deliberation_factors', '').strip() or evaluation.comp_deliberation_factors
            evaluation.alignment_self_rating = get_int('alignment_self_rating') or evaluation.alignment_self_rating
            evaluation.alignment_reflection = request.form.get('alignment_reflection', '').strip() or evaluation.alignment_reflection

            # Timing. The case_evaluation.html template hard-codes
            # `value="0"` on every hidden timer input. When the final submit
            # fires from Step 4 (Wrap-up), the page has been re-rendered after
            # the intermediate Step 3->4 save, so an unconditional assignment
            # would clobber the timer values persisted by that save with 0.
            # Guard each write so a posted 0 never overwrites a
            # previously-stored nonzero value; the JS accumulator only ever
            # produces monotonically increasing values, so the
            # larger-of-the-two rule is safe.
            def _set_timer(name):
                val = get_int(name)
                if val is None or val <= 0:
                    return
                current = getattr(evaluation, name) or 0
                if val > current:
                    setattr(evaluation, name, val)

            _set_timer('time_facts_review')
            _set_timer('time_views_review')
            _set_timer('time_timeline_review')
            _set_timer('time_utility_rating')
            _set_timer('time_comprehension')
            _set_timer('time_alignment')

            # Per-view tab dwell time (inline-layout v8 schema)
            _set_timer('time_view_narrative')
            _set_timer('time_view_timeline')
            _set_timer('time_view_qc')
            _set_timer('time_view_decisions')
            _set_timer('time_view_provisions')

            # Submit semantics depend on which button sent the form. The Wrap-up
            # "Submit Evaluation" button has no `name`, so its submission carries
            # no `next_step` value -- that is the finalize signal. Intermediate
            # "Continue to <step>" buttons carry the target step as `next_step`
            # and only persist progress, even if all 18 utility items are filled.
            next_step = (request.form.get('next_step') or '').strip()
            finalize = (next_step == '') and evaluation.is_complete

            if finalize:
                evaluation.completed_at = datetime.utcnow()
                completed = set(val_session.completed_cases or [])
                completed.add(case_id)
                val_session.completed_cases = list(completed)

                # Time-on-task floor check. The flag is derived from
                # session-level wall-clock divided across the cases the
                # participant has finalized so far, not from the client-side
                # JS timer columns: the Wrap-up step page-reload resets the
                # hidden timer inputs to value="0" before the final submit
                # (see Timing above), so those columns can read zero on a
                # genuine completion. Running average is fine:
                # a participant who paces consistently will get a stable flag
                # across their assigned cases; the few-second-per-case rusher
                # is the screening target, and the running avg flags them
                # at every case.
                if val_session.started_at:
                    floor_seconds = int(os.environ.get('STUDY_TIME_FLOOR_SECONDS', '180'))
                    session_seconds = (datetime.utcnow() - val_session.started_at).total_seconds()
                    avg_seconds_per_case = session_seconds / max(1, len(completed))
                    evaluation.low_effort_flag = avg_seconds_per_case < floor_seconds

            db.session.commit()

            if finalize:
                flash('Evaluation submitted successfully.', 'success')
                if val_session.is_complete:
                    return redirect(url_for('study.retrospective'))
                return redirect(url_for('study.index'))

            flash('Progress saved.', 'info')
            return redirect(url_for('study.evaluate_case', case_id=case_id, step=next_step or 'comprehension'))

        except Exception as e:
            logger.exception(f"Error submitting evaluation for case {case_id}: {str(e)}")
            db.session.rollback()
            flash(f'Error saving evaluation: {str(e)}', 'error')
            return redirect(url_for('study.evaluate_case', case_id=case_id))
    @bp.route('/case/<int:case_id>/reveal')
    def reveal_conclusions(case_id):
        """Return the BER's discussion + conclusions for the Wrap-up step.

    The participant needs an active session; comprehension_complete is
    not required.
    """
        val_session, redirect_resp = _require_session()
        if redirect_resp:
            return jsonify({'error': 'no_session'}), 403

        view_builder = SynthesisViewBuilder()
        return jsonify(view_builder.get_board_conclusions(case_id))
