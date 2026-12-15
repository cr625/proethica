"""The validation-study routes while VALIDATION_STUDY_OPEN is false."""
import pytest


@pytest.fixture
def closed_client(app):
    app.config['VALIDATION_STUDY_OPEN'] = False
    return app.test_client()


def test_default_config_keeps_the_study_closed():
    from config import Config

    assert Config.VALIDATION_STUDY_OPEN is False


@pytest.mark.parametrize('path', ['/validation/', '/validation/orientation', '/validation/case/7'])
def test_participant_pages_show_the_closed_notice(closed_client, path):
    resp = closed_client.get(path)
    assert resp.status_code == 200
    assert 'The validation study is closed' in resp.get_data(as_text=True)


def test_submissions_are_refused(closed_client):
    resp = closed_client.post('/validation/enroll', data={})
    assert resp.status_code == 410
    assert 'The validation study is closed' in resp.get_data(as_text=True)


def test_api_answers_gone(closed_client):
    resp = closed_client.get('/validation/api/evaluable-cases')
    assert resp.status_code == 410
    assert resp.get_json()['error'] == 'The validation study is closed.'


def test_admin_dashboard_stays_available(closed_client):
    resp = closed_client.get('/validation/admin/')
    assert 'The validation study is closed' not in resp.get_data(as_text=True)
