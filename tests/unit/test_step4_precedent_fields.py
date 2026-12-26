"""Retain Board outcomes and reset only the fields written by Step 4."""

from unittest.mock import MagicMock, patch

from app.models.case_precedent_features import CasePrecedentFeatures
from app.services.precedent import phase4_connector
from app.services.precedent.phase4_connector import update_precedent_features_from_phase4
from app.services.step4_synthesis import config as step4_config
from app.services.step4_synthesis import step4_synthesis_service


def _stale_features():
    # A transient ORM instance (never added to a session): the connector flags the
    # extraction_metadata column modified after its in-place edit, which needs the
    # instance state a plain namespace lacks.
    return CasePrecedentFeatures(
        case_id=8,
        principle_tensions=None, obligation_conflicts=None, cited_case_numbers=None,
        cited_case_ids=None, extracted_at=None, extraction_method=None, llm_model_used=None,
        extraction_metadata=None, outcome_type='ethical', outcome_confidence=0.65,
        outcome_reasoning='Ethical indicators: explicit ethical statement',
    )


class TestConnectorUpdatesOutcome:

    def _run(self, features, board_outcome=None):
        model = MagicMock()
        model.query.filter_by.return_value.first.return_value = features
        with patch.object(phase4_connector, 'CasePrecedentFeatures', model), \
             patch.object(phase4_connector, 'db', MagicMock()), \
             patch('app.services.precedent.case_feature_extractor.board_outcome_for_case',
                   return_value=board_outcome):
            return update_precedent_features_from_phase4(
                case_id=8)

    def test_board_conclusions_refresh_the_outcome(self):
        features = _stale_features()
        self._run(features, board_outcome=('mixed', 0.95, 'Board conclusions of both polarities'))
        assert features.outcome_type == 'mixed'
        assert features.outcome_confidence == 0.95
        assert features.outcome_reasoning == 'Board conclusions of both polarities'

    def test_outcome_stands_without_board_conclusions(self):
        features = _stale_features()
        self._run(features, board_outcome=None)
        assert features.outcome_type == 'ethical'


class TestStep4ClearResetsTheFeatureColumns:

    def test_reset_clears_every_step4_column(self):
        features = _stale_features()
        model = MagicMock()
        model.query.filter_by.return_value.first.return_value = features
        with patch('app.models.CasePrecedentFeatures', model):
            step4_config.reset_step4_case_features(8)
        assert features.principle_tensions is None
        assert features.obligation_conflicts is None
        # Ingestion-time fields are not Step 4 fields.
        assert features.outcome_type == 'ethical'

    def test_synthesis_clear_calls_the_reset(self):
        storage = MagicMock()
        storage.query.filter_by.return_value.delete.return_value = 1
        prompts = MagicMock()
        with patch.object(step4_synthesis_service, 'TemporaryRDFStorage', storage), \
             patch.object(step4_synthesis_service, 'ExtractionPrompt', prompts), \
             patch.object(step4_synthesis_service, 'db', MagicMock()) as fake_db, \
             patch.object(step4_config, 'reset_step4_case_features') as reset:
            result = step4_synthesis_service._clear_step4_data(8)
        reset.assert_called_once_with(8)
        fake_db.session.commit.assert_called_once()
        assert result['deleted_entities'] > 0


def test_cited_cases_follow_saved_order_independent_of_database_order():
    from types import SimpleNamespace
    from app.routes.scenario_pipeline.step4 import views

    with patch.object(views, 'Document') as document:
        document.query.filter.return_value = [
            SimpleNamespace(id=127, title='Second', doc_metadata={'case_number': '01-1'}),
            SimpleNamespace(id=126, title='First', doc_metadata={'case_number': '93-3'}),
        ]
        assert views._cited_cases([]) == []
        document.query.filter.assert_not_called()
        assert views._cited_cases([126, 127, 126, 999]) == [
            {'id': 126, 'title': 'First', 'case_number': '93-3'},
            {'id': 127, 'title': 'Second', 'case_number': '01-1'},
        ]
