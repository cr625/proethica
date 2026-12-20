import os

# Keep tests from sending alert emails. config.load_environment() loads the
# local .env even for create_app('testing'), and app/utils/alerting.py reads
# ALERT_* from os.environ, not from app.config, so a .env with
# ALERT_EMAIL_ENABLED=true made every 500 raised in a test send a real email.
# load_dotenv() leaves variables that are already set unchanged, so this must
# run before the first import of app. The conftest also loads for tests/e2e,
# whose live_server calls create_app() without the testing configuration.
os.environ["ALERT_EMAIL_ENABLED"] = "false"

import sys
import pytest
from datetime import datetime
from app import create_app, db
from app.models.world import World
from app.models.scenario import Scenario
from app.models.character import Character
from app.models.condition import Condition
from app.models.resource import Resource
from app.models.event import Action, Event
from app.models.role import Role
from app.models.condition_type import ConditionType
from app.models.resource_type import ResourceType
from app.models.user import User


@pytest.fixture(scope="session")
def setup_test_database():
    """Set up the test database for all tests.

    Creates all tables using SQLAlchemy's db.create_all() to ensure
    the test database schema matches the production models.
    Uses PostgreSQL (ai_ethical_dm_test) for production parity.
    """
    os.environ['FLASK_ENV'] = 'testing'

    # Create app to get database connection
    app = create_app('testing')

    print("Setting up test database with db.create_all()...")

    with app.app_context():
        # Drop all tables/views inside the public schema individually instead of
        # `DROP SCHEMA public CASCADE`. The schema-level drop also removes
        # extensions installed in public (notably pgvector), which on managed
        # hosts can only be reinstalled by a superuser. Per-object drops leave
        # the schema and its extensions intact.
        db.session.execute(db.text("""
            DO $$
            DECLARE r RECORD;
            BEGIN
                FOR r IN SELECT viewname FROM pg_views WHERE schemaname = 'public' LOOP
                    EXECUTE 'DROP VIEW IF EXISTS public.' || quote_ident(r.viewname) || ' CASCADE';
                END LOOP;
                FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
                    EXECUTE 'DROP TABLE IF EXISTS public.' || quote_ident(r.tablename) || ' CASCADE';
                END LOOP;
            END $$;
        """))
        # No-op once installed. pgvector is not marked trusted on the
        # production server, so a fresh ai_ethical_dm_test needs a one-time
        # superuser install: `sudo -u postgres psql -d ai_ethical_dm_test
        # -c "CREATE EXTENSION IF NOT EXISTS vector;"`.
        db.session.execute(db.text('CREATE EXTENSION IF NOT EXISTS vector'))
        db.session.commit()
        print("Reset public schema (tables/views only; extensions preserved).")

        # Create all tables from models
        db.create_all()

        # Create raw SQL tables not in SQLAlchemy models
        db.session.execute(db.text("""
            CREATE TABLE IF NOT EXISTS precedent_similarity_cache (
                id SERIAL PRIMARY KEY,
                source_case_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
                target_case_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
                facts_similarity DOUBLE PRECISION,
                discussion_similarity DOUBLE PRECISION,
                conclusion_similarity DOUBLE PRECISION,
                provision_overlap DOUBLE PRECISION,
                outcome_alignment DOUBLE PRECISION,
                tag_overlap DOUBLE PRECISION,
                principle_overlap DOUBLE PRECISION,
                component_similarity DOUBLE PRECISION,
                overall_similarity DOUBLE PRECISION,
                weights_used JSONB,
                computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                computation_method VARCHAR(50),
                UNIQUE (source_case_id, target_case_id)
            )
        """))

        db.session.commit()
        print("Created all tables from SQLAlchemy models.")

    print("Test database setup complete.")

    yield

    # Tables persist after tests for debugging; drop_all() runs on next test session


@pytest.fixture
def app(setup_test_database):
    """Create and configure a Flask app for testing."""
    # Set the testing configuration
    os.environ['FLASK_ENV'] = 'testing'
    
    # Create the app with the testing configuration
    app = create_app('testing')
    
    # Start a fresh database session
    with app.app_context():
        # Reset all tables to a clean slate for each test, keeping the schema.
        #
        # ANTI-HANG: a per-table TRUNCATE loop acquires ACCESS EXCLUSIVE locks incrementally
        # (deadlock-prone) and on any error leaves the connection idle-in-transaction holding
        # those locks, so the NEXT test's TRUNCATE waits forever. Instead: lock_timeout and
        # statement_timeout make a blocked statement ABORT (never hang), ALL tables are
        # truncated in ONE atomic statement (single lock acquisition, no incremental
        # deadlock), and the commit goes via the ORM (releases the connection -- no idle-in-tx leak).
        db.session.execute(db.text("SET lock_timeout = '15s'"))
        db.session.execute(db.text("SET statement_timeout = '120s'"))
        tables = [f'"{t.name}"' for t in db.metadata.sorted_tables]
        if tables:
            try:
                db.session.execute(db.text(f'TRUNCATE TABLE {", ".join(tables)} CASCADE'))
                db.session.commit()
            except Exception as e:
                # A lock_timeout/abort here means a leftover connection holds a lock; roll back
                # so we do not poison the session, and surface it instead of hanging.
                db.session.rollback()
                print(f"Warning: table reset failed (no hang): {e}")

    yield app

    # Clean up after the test: roll back any open transaction and return the connection
    # to the pool (prevents an idle-in-transaction connection from blocking the next test).
    with app.app_context():
        db.session.rollback()
        db.session.remove()


@pytest.fixture
def client(app):
    """A test client for the app."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """A test CLI runner for the app."""
    return app.test_cli_runner()


@pytest.fixture
def app_context(app):
    """An application context for the app."""
    with app.app_context() as ctx:
        yield ctx


@pytest.fixture
def create_test_user(app_context):
    """Create a test user."""
    def _create_test_user(username='testuser', email='test@example.com', password='password'):
        user = User(username=username, email=email, password=password)
        db.session.add(user)
        db.session.commit()
        return user
    return _create_test_user


@pytest.fixture
def create_test_world(app_context):
    """Create a test world."""
    def _create_test_world(name='Test World', description='This is a test world', ontology_source=None):
        world = World(
            name=name,
            description=description,
            ontology_source=ontology_source,
            world_metadata={}
        )
        db.session.add(world)
        db.session.commit()
        return world
    return _create_test_world


@pytest.fixture
def create_test_scenario(app_context):
    """Create a test scenario."""
    def _create_test_scenario(world_id, name='Test Scenario', description='This is a test scenario'):
        scenario = Scenario(
            name=name,
            description=description,
            world_id=world_id,
            metadata={}
        )
        db.session.add(scenario)
        db.session.commit()
        return scenario
    return _create_test_scenario


@pytest.fixture
def create_test_role(app_context):
    """Create a test role."""
    def _create_test_role(world_id, name='Test Role', description='This is a test role'):
        role = Role(
            name=name,
            description=description,
            world_id=world_id
        )
        db.session.add(role)
        db.session.commit()
        return role
    return _create_test_role


@pytest.fixture
def create_test_condition_type(app_context):
    """Create a test condition type."""
    def _create_test_condition_type(world_id, name='Test Condition Type', description='This is a test condition type'):
        condition_type = ConditionType(
            name=name,
            description=description,
            world_id=world_id,
            category='test'
        )
        db.session.add(condition_type)
        db.session.commit()
        return condition_type
    return _create_test_condition_type


@pytest.fixture
def create_test_resource_type(app_context):
    """Create a test resource type."""
    def _create_test_resource_type(world_id, name='Test Resource Type', description='This is a test resource type'):
        resource_type = ResourceType(
            name=name,
            description=description,
            world_id=world_id,
            category='test'
        )
        db.session.add(resource_type)
        db.session.commit()
        return resource_type
    return _create_test_resource_type


@pytest.fixture
def create_test_character(app_context):
    """Create a test character."""
    def _create_test_character(scenario_id, role_id=None, name='Test Character'):
        character = Character(
            name=name,
            scenario_id=scenario_id,
            role_id=role_id,
            attributes={}
        )
        db.session.add(character)
        db.session.commit()
        return character
    return _create_test_character


@pytest.fixture
def create_test_condition(app_context):
    """Create a test condition."""
    def _create_test_condition(character_id, condition_type_id=None, name='Test Condition', description='This is a test condition'):
        condition = Condition(
            name=name,
            description=description,
            character_id=character_id,
            condition_type_id=condition_type_id,
            severity=1
        )
        db.session.add(condition)
        db.session.commit()
        return condition
    return _create_test_condition


@pytest.fixture
def create_test_resource(app_context):
    """Create a test resource."""
    def _create_test_resource(scenario_id, resource_type_id=None, name='Test Resource', quantity=1):
        resource = Resource(
            name=name,
            scenario_id=scenario_id,
            resource_type_id=resource_type_id,
            quantity=quantity,
            description='This is a test resource'
        )
        db.session.add(resource)
        db.session.commit()
        return resource
    return _create_test_resource


@pytest.fixture
def create_test_action(app_context):
    """Create a test action."""
    def _create_test_action(scenario_id, character_id=None, name='Test Action', description='This is a test action'):
        action = Action(
            name=name,
            description=description,
            scenario_id=scenario_id,
            character_id=character_id,
            action_time=datetime.now(),
            action_type='test',
            parameters={},
            is_decision=False
        )
        db.session.add(action)
        db.session.commit()
        return action
    return _create_test_action


@pytest.fixture
def create_test_event(app_context):
    """Create a test event."""
    def _create_test_event(scenario_id, character_id=None, action_id=None, description='This is a test event'):
        event = Event(
            scenario_id=scenario_id,
            event_time=datetime.now(),
            description=description,
            character_id=character_id,
            action_id=action_id,
            parameters={}
        )
        db.session.add(event)
        db.session.commit()
        return event
    return _create_test_event


@pytest.fixture
def auth_client(client, create_test_user):
    """A test client with authentication."""
    user = create_test_user()
    client.post('/auth/login', data={
        'username': 'testuser',
        'password': 'password',
        'remember_me': False,
        'submit': 'Sign In'
    }, follow_redirects=True)
    return client


@pytest.fixture
def create_admin_user(app_context):
    """Create a test admin user."""
    def _create_admin_user(username='adminuser', email='admin@example.com', password='adminpassword'):
        user = User(username=username, email=email, password=password)
        user.is_admin = True
        db.session.add(user)
        db.session.commit()
        return user
    return _create_admin_user


@pytest.fixture
def admin_client(client, create_admin_user):
    """A test client with admin authentication."""
    user = create_admin_user()
    client.post('/auth/login', data={
        'username': 'adminuser',
        'password': 'adminpassword',
        'remember_me': False,
        'submit': 'Sign In'
    }, follow_redirects=True)
    return client


# Mock LLM fixtures for fast unit testing

@pytest.fixture
def mock_llm_client():
    """
    Provide a mock LLM client that returns pre-defined responses from fixtures.

    Usage:
        def test_role_extraction(mock_llm_client):
            extractor = DualRoleExtractor(llm_client=mock_llm_client)
            classes, individuals = extractor.extract_dual_roles(...)
    """
    from tests.mocks import MockLLMClient
    return MockLLMClient()


@pytest.fixture
def mock_llm_client_factory():
    """
    Provide a factory for creating mock LLM clients with custom overrides.

    Usage:
        def test_custom_response(mock_llm_client_factory):
            client = mock_llm_client_factory.create_with_overrides({
                'roles_facts': {'new_role_classes': [...], 'role_individuals': [...]}
            })
    """
    from tests.mocks.llm_client import MockLLMClientFactory
    return MockLLMClientFactory()


@pytest.fixture
def sample_case_text():
    """
    Provide sample case text for extraction tests.
    Based on Case 7 (AI in Engineering Practice).
    """
    return """
    Engineer A, an environmental engineer with several years of experience and holding a professional
    engineering license, was retained by Client W to prepare a comprehensive report addressing the
    manufacture, use, and characteristics of an organic compound identified as an emerging contaminant
    of concern. This work required Engineer A to perform an analysis of groundwater monitoring data
    from a site Engineer A had been observing for over a year. In addition, Engineer A was tasked to
    develop engineering design documents (plans and specifications) for modifications to groundwater
    infrastructure at the same site.

    Engineer A is known for their strong technical expertise but is, personally, less confident in
    their technical writing. Previously, Engineer A had relied on guidance and quality assurance
    reviews by their mentor and supervisor, Engineer B, to refine report drafts. But Engineer B
    recently retired and was no longer available to Engineer A in a work capacity.

    Faced with the need to deliver both the report and the engineering design documents without the
    review by and mentorship from Engineer B, Engineer A opted to use open-sourced artificial
    intelligence (AI) software to create an initial draft of the necessary report and to use
    AI-assisted drafting tools to generate preliminary design documents.
    """


@pytest.fixture
def sample_case_id():
    """Provide a sample case ID for extraction tests."""
    return 7
