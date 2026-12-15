"""
Coverage for ANONYMOUS_MODE, which withholds author-identifying surfaces for a
double-blind review.

TestingConfig sets ANONYMOUS_MODE = False so the rest of the suite exercises the
real flows, so every test here opts back in explicitly.
"""
import pytest


@pytest.fixture
def anon_client(app):
    """Test client with the anonymization active."""
    app.config['ANONYMOUS_MODE'] = True
    return app.test_client()


def test_validation_blueprint_withheld(anon_client):
    """
    The validation-study routes are unreachable, so the IRB consent documents
    are not served. The notice does not name what it withholds.
    """
    resp = anon_client.get('/validation/')
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    assert 'anonymous peer review' in body
    assert 'Rauch' not in body
    assert 'Drexel' not in body


def test_footer_repository_link_withheld(anon_client):
    """The footer repository link identifies the author's account; it renders on
    every page, so it is the highest-exposure single item."""
    body = anon_client.get('/').get_data(as_text=True)
    assert 'github.com/cr625' not in body


def test_login_contact_address_withheld(anon_client):
    body = anon_client.get('/auth/login').get_data(as_text=True)
    assert 'cr625@drexel.edu' not in body
    assert 'registered collaborators' in body


def test_disabled_by_default_in_tests(client):
    """
    Guard against the flag silently switching on for the rest of the suite. If
    this fails, the validation-study e2e coverage is being skipped rather than
    run.
    """
    resp = client.get('/validation/')
    assert resp.status_code == 200


def test_config_default_is_not_anonymous():
    """An unconfigured deployment serves content; the flag is an opt-in."""
    from config import Config

    assert Config.ANONYMOUS_MODE is False


def test_flag_off_shows_repository_link(app):
    """With the flag off, the footer carries the repository link again."""
    app.config['ANONYMOUS_MODE'] = False
    body = app.test_client().get('/').get_data(as_text=True)
    assert 'github.com/cr625/proethica' in body
