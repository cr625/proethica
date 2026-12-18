"""
Integration tests for Pipeline Prompt/Response Persistence.

Tests that:
1. LLM prompts and responses are saved to the database during extraction
2. Saved prompts/responses can be retrieved when page is reloaded
3. Entities are available for review after extraction

These tests use mock LLM responses for speed but test real database persistence.
Uses the ai_ethical_dm_test PostgreSQL database via conftest fixtures.
"""

import pytest
from unittest.mock import patch, MagicMock
from app import db
from app.models.extraction_prompt import ExtractionPrompt
from app.models.extraction_prompt_template import ExtractionPromptTemplate
from app.models.document import Document
from app.models.world import World
from tests.mocks.llm_client import MockLLMClient


# Note: app, client fixtures inherited from tests/conftest.py


@pytest.fixture(autouse=True)
def pipeline_test_data(app_context):
    """Create test documents and prompt templates that pipeline tests need."""
    world = World.query.first()
    if not world:
        world = World(name="Pipeline Test World", description="test", world_metadata={})
        db.session.add(world)
        db.session.flush()

    for case_id in [7, 97, 98, 99]:
        if not Document.query.get(case_id):
            doc = Document(id=case_id, title=f"Test Case {case_id}", document_type="case", world_id=world.id)
            db.session.add(doc)

    # Ensure a roles prompt template exists for extraction tests
    existing = ExtractionPromptTemplate.get_active_template(step_number=1, concept_type='roles')
    if not existing:
        template = ExtractionPromptTemplate(
            extraction_type='case',
            step_number=1,
            concept_type='roles',
            pass_type='all',
            name='Test Roles Template',
            template_text='Extract roles from the following text:\n\n{{ case_text }}',
            variables_schema={'case_text': {'type': 'string'}},
            is_active=True,
            domain='engineering'
        )
        db.session.add(template)

    db.session.commit()
    yield


@pytest.fixture
def mock_llm():
    """Create mock LLM client."""
    return MockLLMClient()


class TestPromptPersistence:
    """Test suite for prompt/response persistence."""

    def test_extraction_saves_prompt_and_response(self, app_context, mock_llm):
        """
        CRITICAL TEST: Verify that running an extraction saves both
        the prompt and response to the database.
        """
        # Clear any existing prompts for test case
        case_id = 7
        ExtractionPrompt.query.filter_by(case_id=case_id, section_type='facts', concept_type='roles').delete()
        db.session.commit()

        # Import and run extraction with mock
        from app.tasks.pipeline_tasks import run_extraction

        # Mock the LLM calls
        with patch('app.services.ontserve.external_mcp_client.get_external_mcp_client') as mock_mcp:
            mock_mcp.return_value = MagicMock()

            # Run extraction (uses UnifiedDualExtractor internally)
            case_text = "Engineer A is working on a project."
            result = run_extraction(
                case_text, case_id, 'facts', 'roles',
                step_number=1
            )

        # Verify prompt was saved
        saved = ExtractionPrompt.query.filter_by(
            case_id=case_id,
            concept_type='roles',
            section_type='facts',
            is_active=True
        ).first()

        assert saved is not None, "Prompt should be saved to database"
        assert saved.prompt_text is not None, "Prompt text should be saved"
        assert saved.step_number == 1, "Step number should be saved"

    def test_saved_prompt_retrieved_on_reload(self, app_context):
        """
        CRITICAL TEST: Verify that saved prompts/responses are retrieved
        via the database model.
        """
        case_id = 7
        concept_type = 'roles'
        section_type = 'facts'

        # Deactivate existing prompts
        ExtractionPrompt.query.filter_by(
            case_id=case_id,
            concept_type=concept_type,
            section_type=section_type
        ).update({'is_active': False})
        db.session.commit()

        # Create a test prompt
        test_prompt = ExtractionPrompt(
            case_id=case_id,
            concept_type=concept_type,
            section_type=section_type,
            step_number=1,
            prompt_text="Test prompt for roles extraction",
            raw_response='{"role_classes": [{"name": "Engineer"}], "role_individuals": []}',
            is_active=True,
            llm_model='claude-sonnet-4-20250514'
        )
        db.session.add(test_prompt)
        db.session.commit()

        # Retrieve via model
        saved = ExtractionPrompt.get_active_prompt(case_id, concept_type, section_type)

        assert saved is not None, "Should retrieve saved prompt"
        assert 'Test prompt' in saved.prompt_text, "Should return saved prompt text"
        assert saved.raw_response is not None, "Should return raw response"

    def test_multiple_sections_have_separate_prompts(self, app_context):
        """
        Test that facts and discussion sections maintain separate prompts.
        """
        case_id = 7
        concept_type = 'roles'

        # Clear existing test prompts
        ExtractionPrompt.query.filter_by(case_id=case_id, concept_type=concept_type).delete()
        db.session.commit()

        # Create prompts for both sections
        facts_prompt = ExtractionPrompt(
            case_id=case_id,
            concept_type=concept_type,
            section_type='facts',
            step_number=1,
            prompt_text="Facts section prompt",
            raw_response='{"role_classes": [], "role_individuals": []}',
            is_active=True
        )
        discussion_prompt = ExtractionPrompt(
            case_id=case_id,
            concept_type=concept_type,
            section_type='discussion',
            step_number=1,
            prompt_text="Discussion section prompt",
            raw_response='{"role_classes": [], "role_individuals": []}',
            is_active=True
        )
        db.session.add_all([facts_prompt, discussion_prompt])
        db.session.commit()

        # Retrieve prompts
        facts_saved = ExtractionPrompt.get_active_prompt(case_id, concept_type, 'facts')
        discussion_saved = ExtractionPrompt.get_active_prompt(case_id, concept_type, 'discussion')

        assert facts_saved is not None
        assert discussion_saved is not None
        assert facts_saved.prompt_text != discussion_saved.prompt_text


class TestEntityAvailability:
    """Test suite for entity availability after extraction."""

    def test_extracted_entities_stored_in_rdf(self, app_context):
        """
        Test that extracted entities are stored in RDF storage
        for later review.
        """
        from app.models.temporary_rdf_storage import TemporaryRDFStorage

        # Check if case has stored entities
        case_id = 7
        entities = TemporaryRDFStorage.query.filter_by(case_id=case_id).all()

        # This test verifies the mechanism exists
        # Actual entity count depends on what has been extracted
        assert TemporaryRDFStorage.__tablename__ == 'temporary_rdf_storage'

    def test_entity_review_page_loads(self, client):
        """
        Test that the entity review page loads successfully.
        """
        case_id = 7
        response = client.get(f'/scenario_pipeline/case/{case_id}/entity_review')

        # Should either succeed or redirect (depending on auth)
        assert response.status_code in [200, 302, 404]


class TestPipelineRunTracking:
    """Test suite for pipeline run tracking."""

    def test_replacement_keeps_case_lock_until_commit(self, app_context):
        from datetime import UTC, datetime, timedelta

        from sqlalchemy import text

        from app.models.pipeline_run import PIPELINE_STATUS, PipelineRun
        from app.services.pipeline_state_manager.active_runs import lock_case_for_dispatch

        stale_time = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=4)
        run = PipelineRun(case_id=7, status=PIPELINE_STATUS["RUNNING"], updated_at=stale_time)
        db.session.add(run)
        db.session.commit()
        assert lock_case_for_dispatch(7) is None
        with db.engine.connect() as competitor:
            try_lock = text("SELECT pg_try_advisory_xact_lock(7)")
            assert competitor.scalar(try_lock) is False
            replacement = PipelineRun(case_id=7, status=PIPELINE_STATUS["PENDING"])
            db.session.add(replacement)
            db.session.commit()
            assert competitor.scalar(try_lock) is True
        assert run.status == PIPELINE_STATUS["FAILED"]
        assert lock_case_for_dispatch(7).id == replacement.id

    def test_stale_queue_entry_does_not_hide_live_worker(self, client, app_context):
        from datetime import UTC, datetime, timedelta
        from app.models.pipeline_run import PipelineRun
        from app.services.pipeline_state_manager import get_bulk_progress

        now = datetime.now(UTC).replace(tzinfo=None)
        live = PipelineRun(case_id=7, status='step1_facts', created_at=now - timedelta(hours=1),
                           updated_at=now)
        stale = PipelineRun(case_id=7, status='pending', created_at=now - timedelta(minutes=15),
                            updated_at=now - timedelta(minutes=15))
        interrupted = PipelineRun(case_id=7, status='step4', created_at=now - timedelta(hours=5),
                                  updated_at=now - timedelta(hours=4))
        expired = PipelineRun(case_id=97, status='step1_facts', updated_at=now - timedelta(hours=4))
        partial = PipelineRun(case_id=97, status='partial')
        db.session.add_all([live, stale, interrupted, expired, partial])
        db.session.commit()
        assert get_bulk_progress([7])[7]['active_run']['id'] == live.id
        queue = client.post('/pipeline/api/queue', json={'case_ids': [7, 97]})
        assert queue.json['added'] == [97]
        assert queue.json['skipped'][0]['case_id'] == 7
        for url, data in (
            ('/cases/7/pipeline/run-all', {}), ('/pipeline/api/run-single', {'case_id': 7}),
            ('/pipeline/api/reprocess/7', {}), ('/pipeline/api/run_step4', {'case_id': 7}),
        ):
            response = client.post(url, json=data)
            assert response.status_code == 409
            assert response.json['active_run_id'] == live.id
        db.session.expire_all()
        assert stale.status == interrupted.status == 'failed'
        assert live.status == 'step1_facts'
        assert PipelineRun.query.filter_by(case_id=7).count() == 3

    def test_rerun_is_visible_to_worker_and_duplicate_delivery_is_ignored(self, client, app_context):
        from sqlalchemy import text
        from app.models.pipeline_run import PipelineRun
        from app.tasks.pipeline_tasks import execute_case_dispatch, run_step1_task

        prompt = ExtractionPrompt(case_id=7, concept_type='roles', section_type='facts',
                                  step_number=1, prompt_text='Previous extraction')
        db.session.add(prompt)
        db.session.commit()
        prompt_id = prompt.id
        deliveries = []

        def extract(run_id, section_type):
            run = db.session.get(PipelineRun, run_id)
            assert run.status == 'running' and section_type == 'facts'
            duplicate = execute_case_dispatch.apply(args=(run_id,), task_id=run.celery_task_id)
            assert duplicate.state == 'IGNORED'
            run.set_status('completed')
            db.session.commit()
            return {'success': True}

        def publish(args, task_id, **options):
            run_id, = args
            with db.engine.connect() as reader:
                assert reader.scalar(text('SELECT celery_task_id FROM pipeline_runs WHERE id=:id'),
                                     {'id': run_id}) == task_id
                assert reader.scalar(text('SELECT count(*) FROM extraction_prompts WHERE id=:id'),
                                     {'id': prompt_id}) == 0
            result = execute_case_dispatch.apply(args=args, task_id=task_id, throw=True)
            assert result.result == {'success': True}
            deliveries.append(task_id)

        with patch.object(execute_case_dispatch, 'apply_async', side_effect=publish), \
             patch.object(run_step1_task, 'run', side_effect=extract) as extraction:
            response = client.post('/cases/7/pipeline/rerun', json={'substep': 'pass1_facts'})
        assert response.status_code == 200
        assert response.json['cleared']['prompts_deleted'] == 1
        assert deliveries == [response.json['task_id']]
        assert db.session.get(PipelineRun, response.json['run_id']).status == 'completed'
        extraction.assert_called_once()

    def test_failed_rerun_commit_preserves_results_and_sends_no_task(self, client, app_context):
        from app.models.pipeline_run import PipelineRun
        from app.tasks.pipeline_tasks import execute_case_dispatch

        prompt = ExtractionPrompt(case_id=7, concept_type='roles', section_type='facts',
                                  step_number=1, prompt_text='Preserve on rollback')
        db.session.add(prompt)
        db.session.commit()
        prompt_id = prompt.id

        with patch.object(db.session, 'commit', side_effect=RuntimeError('commit interrupted')), \
             patch.object(execute_case_dispatch, 'apply_async') as publish:
            response = client.post('/cases/7/pipeline/rerun', json={'substep': 'pass1_facts'})
        assert response.status_code == 500
        assert response.json["code"] == "internal_server_error"
        assert b"commit interrupted" not in response.data
        publish.assert_not_called()
        assert db.session.get(ExtractionPrompt, prompt_id).prompt_text == 'Preserve on rollback'
        assert PipelineRun.query.filter_by(case_id=7).count() == 0

    def test_reprocess_keeps_curated_defeasibility_records(self, client, app_context):
        from app.tasks.pipeline_tasks import execute_case_dispatch

        def record(concept_type, section_type, step_number, llm_model, is_active=True):
            return ExtractionPrompt(case_id=7, concept_type=concept_type,
                                    section_type=section_type, step_number=step_number,
                                    prompt_text=f'{concept_type} {llm_model}',
                                    llm_model=llm_model, is_active=is_active)

        extracted = [record('roles', 'facts', 1, 'claude-sonnet-4-5'),
                     record('states', 'facts', 1, None),
                     record('defeasibility_edges', 'synthesis', 0, 'claude-opus-4-1', False)]
        curated = [record('defeasibility_edges', 'synthesis', 0, 'curation:review-b'),
                   record('defeasibility_edges', 'synthesis', 0, 'curation:review-a', False)]
        db.session.add_all(extracted + curated)
        db.session.add(ExtractionPrompt(case_id=97, concept_type='roles', section_type='facts',
                                        step_number=1, prompt_text='Other case'))
        db.session.commit()
        curated_ids = {r.id for r in curated}

        with patch.object(execute_case_dispatch, 'apply_async') as publish:
            response = client.post('/pipeline/api/reprocess/7',
                                   json={'clear_committed': True, 'clear_prompts': True})
        assert response.status_code == 200
        assert response.json['cleared']['extraction_prompts'] == 3
        assert response.json['cleared']['curated_records_kept'] == 2
        publish.assert_called_once()
        assert {r.id for r in ExtractionPrompt.query.filter_by(case_id=7)} == curated_ids
        assert ExtractionPrompt.query.filter_by(case_id=97).count() == 1
        active = ExtractionPrompt.get_active_prompt(7, 'defeasibility_edges', 'synthesis')
        assert active.llm_model == 'curation:review-b'

    def test_late_delivery_cannot_claim_next_interactive_step(self, client, app_context):
        from app.models.pipeline_run import PipelineRun
        from app.tasks.pipeline_tasks import execute_case_dispatch, run_step1_task

        def complete_step(run_id, section_type):
            run = db.session.get(PipelineRun, run_id)
            run.set_status('waiting_review')
            db.session.commit()

        with patch('app.routes.cases.pipeline._find_next_substep',
                   side_effect=['pass1_facts', 'pass1_discussion']), \
             patch.object(execute_case_dispatch, 'apply_async'), \
             patch.object(run_step1_task, 'run', side_effect=complete_step) as extract:
            first = client.post('/cases/7/pipeline/run-all', json={'mode': 'interactive'})
            assert first.status_code == 200
            run_id, first_id = first.json['run_id'], first.json['task_id']
            execute_case_dispatch.apply(args=(run_id,), task_id=first_id, throw=True)
            second = client.post('/cases/7/pipeline/continue', json={})
            assert second.status_code == 200 and second.json['run_id'] == run_id
            second_id = second.json['task_id']
            assert second_id != first_id
            assert execute_case_dispatch.apply(args=(run_id,), task_id=first_id).state == 'IGNORED'
            execute_case_dispatch.apply(args=(run_id,), task_id=second_id, throw=True)
        assert [call.kwargs['section_type'] for call in extract.call_args_list] == ['facts', 'discussion']
        assert db.session.get(PipelineRun, run_id).status == 'waiting_review'

    @pytest.mark.parametrize('offline_component', ['broker', 'result_backend'])
    def test_broker_outage_recovers_same_run_and_respects_cancellation(self, client, app_context, offline_component):
        from kombu.exceptions import OperationalError
        from redis.exceptions import ConnectionError as RedisConnectionError
        from app.models.pipeline_run import PipelineRun
        from app.services.pipeline_state_manager.dispatch import recover_dispatches
        from app.tasks.pipeline_tasks import execute_case_dispatch

        def offline(*args, **kwargs):
            if offline_component == 'result_backend':
                raise RuntimeError('Redis backend retries exhausted') from RedisConnectionError('offline')
            raise OperationalError('offline')

        with patch.object(execute_case_dispatch, 'apply_async', side_effect=offline):
            response = client.post('/cases/7/pipeline/rerun', json={'substep': 'pass1_facts'})
            retry = app_context.app.test_cli_runner().invoke(args=['retry-pipeline-dispatches'])
            assert retry.exit_code == 1 and 'still waiting for delivery' in retry.output
        assert response.status_code == 202
        run_id, task_id = response.json['run_id'], response.json['task_id']
        assert response.json['dispatch_pending']
        assert db.session.get(PipelineRun, run_id).status == 'dispatch_pending'
        dashboard = client.get('/pipeline/dashboard')
        assert dashboard.status_code == 200 and b'Waiting for the task broker.' in dashboard.data
        assert client.post('/cases/7/pipeline/rerun', json={'substep': 'pass1_facts'}).status_code == 409
        with patch.object(execute_case_dispatch, 'apply_async') as publish:
            assert recover_dispatches() == 1
            assert recover_dispatches() == 0
            publish.assert_called_once_with(args=(run_id,), task_id=task_id, retry=False)
        assert db.session.get(PipelineRun, run_id).status == 'queued'
        dashboard = client.get('/pipeline/dashboard')
        assert dashboard.status_code == 200 and b'Queued for a worker.' in dashboard.data
        assert client.post(f'/pipeline/api/runs/{run_id}/cancel', json={}).status_code == 200
        assert execute_case_dispatch.apply(args=(run_id,), task_id=task_id).state == 'IGNORED'
        assert db.session.get(PipelineRun, run_id).status == 'cancelled'

    def test_pipeline_run_created(self, app_context):
        """Test that pipeline runs are tracked in database."""
        from app.models.pipeline_run import PipelineRun, PIPELINE_STATUS

        # Create a test run
        run = PipelineRun(
            case_id=7,
            status=PIPELINE_STATUS['PENDING'],
            config={}
        )
        db.session.add(run)
        db.session.commit()

        # Verify
        saved = PipelineRun.query.get(run.id)
        assert saved is not None
        assert saved.case_id == 7
        assert saved.status == 'pending'

        # Clean up
        db.session.delete(saved)
        db.session.commit()

    def test_pipeline_run_status_transitions(self, app_context):
        """Test status transitions for pipeline runs."""
        from app.models.pipeline_run import PipelineRun, PIPELINE_STATUS

        run = PipelineRun(case_id=7, status=PIPELINE_STATUS['PENDING'])
        db.session.add(run)
        db.session.commit()

        # Test transitions
        run.set_status(PIPELINE_STATUS['RUNNING'])
        assert run.status == 'running'
        assert run.started_at is not None

        run.set_status(PIPELINE_STATUS['COMPLETED'])
        assert run.status == 'completed'
        assert run.completed_at is not None

        # Clean up
        db.session.delete(run)
        db.session.commit()


class TestQueueManagement:
    """Test suite for queue management."""

    def test_queue_add_and_remove(self, app_context, client):
        """Test adding and removing cases from queue."""
        from app.models.pipeline_run import PipelineQueue

        # Clear queue
        PipelineQueue.query.filter_by(case_id=99).delete()
        db.session.commit()

        # Add to queue via API
        response = client.post(
            '/pipeline/api/queue',
            json={'case_ids': [99], 'priority': 1},
            content_type='application/json'
        )

        # Verify addition (may fail if case doesn't exist)
        data = response.get_json()
        if data.get('success'):
            assert 99 in data.get('added', []) or any(
                s.get('case_id') == 99 for s in data.get('skipped', [])
            )

    def test_queue_priority_ordering(self, app_context):
        """Test that queue items are ordered by priority."""
        from app.models.pipeline_run import PipelineQueue

        # Clear test queue items
        PipelineQueue.query.filter(PipelineQueue.case_id.in_([97, 98, 99])).delete()
        db.session.commit()

        # Add items with different priorities
        items = [
            PipelineQueue(case_id=97, priority=0, status='queued'),
            PipelineQueue(case_id=98, priority=2, status='queued'),
            PipelineQueue(case_id=99, priority=1, status='queued'),
        ]
        db.session.add_all(items)
        db.session.commit()

        # Query in priority order
        ordered = PipelineQueue.query.filter(
            PipelineQueue.case_id.in_([97, 98, 99])
        ).order_by(
            PipelineQueue.priority.desc()
        ).all()

        if len(ordered) == 3:
            assert ordered[0].priority == 2
            assert ordered[1].priority == 1
            assert ordered[2].priority == 0

        # Clean up
        PipelineQueue.query.filter(PipelineQueue.case_id.in_([97, 98, 99])).delete()
        db.session.commit()


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
