"""OntServe engine lifetime across requests and worker processes."""

from unittest.mock import MagicMock

import pytest
import sqlalchemy
from flask import Blueprint, Flask

from app.routes.cases import listing
from app.services.ontserve import ontserve_config
from app.services.search.deep_search_service import DeepSearchService
from app.services.search.unified_search_service import UnifiedSearchService


@pytest.fixture
def engine_factory(monkeypatch):
    monkeypatch.setattr(ontserve_config, "_engine", None)
    monkeypatch.setattr(ontserve_config, "_engine_pid", None)
    monkeypatch.setattr(ontserve_config, "get_ontserve_db_url", lambda: "postgresql:///ontserve")
    factory = MagicMock()
    monkeypatch.setattr(sqlalchemy, "create_engine", factory)
    return factory


def test_repeated_case_searches_share_one_engine(monkeypatch, engine_factory):
    app = Flask(__name__)
    app.testing = True
    cases = Blueprint("cases", __name__, url_prefix="/cases")
    listing.register_listing_routes(cases)
    app.register_blueprint(cases)

    # Run the real search methods and their connection scopes with empty query results.
    engine = engine_factory.return_value
    conn = engine.connect.return_value.__enter__.return_value
    conn.execute.return_value.fetchall.return_value = []
    monkeypatch.setattr(UnifiedSearchService, "_query_vector", lambda self, query: None)
    monkeypatch.setattr(DeepSearchService, "_query_vector_str", lambda self, query: "[0]")
    monkeypatch.setattr(DeepSearchService, "app_session", MagicMock())
    monkeypatch.setattr(listing, "Document", MagicMock())
    monkeypatch.setattr(listing, "World", MagicMock())
    monkeypatch.setattr(listing, "SectionEmbeddingService", MagicMock())
    render = MagicMock(return_value="ok")
    monkeypatch.setattr(listing, "render_template", render)

    client = app.test_client()
    for mode in ("", "deep", "", "deep"):
        response = client.get("/cases/search", query_string={"query": "safety", "mode": mode})
        assert response.status_code == 200
        assert render.call_args.kwargs["entity_error"] is None
        assert render.call_args.kwargs["error"] is None

    engine_factory.assert_called_once_with(
        "postgresql:///ontserve", pool_pre_ping=True, pool_recycle=300, pool_size=2, max_overflow=3
    )
    # All four requests run entity search. Two also run deep search.
    assert engine.connect.call_count == 6
    assert engine.connect.return_value.__exit__.call_count == 6


def test_injected_engines_bypass_shared_engine(engine_factory):
    injected = MagicMock()
    assert UnifiedSearchService(engine=injected).engine is injected
    assert DeepSearchService(ontserve_engine=injected).engine is injected
    engine_factory.assert_not_called()


def test_preloaded_services_replace_inherited_engine(monkeypatch, engine_factory):
    parent, child = MagicMock(), MagicMock()
    engine_factory.side_effect = [parent, child]
    unified = UnifiedSearchService()
    deep = DeepSearchService()
    engine_factory.assert_not_called()
    assert unified.engine is deep.engine is parent

    # Simulate a worker using the same service instances after fork.
    monkeypatch.setattr(ontserve_config, "_engine_pid", -1)
    assert deep.engine is unified.engine is child
    parent.dispose.assert_called_once_with(close=False)
    child.dispose.assert_not_called()
    assert engine_factory.call_count == 2
