"""Anonymous access to case and administrative routes in each server profile."""

from secrets import token_hex
from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup

from app import create_app


@pytest.mark.parametrize(
    ("profile", "case_redirect", "admin_status", "admin_redirect"),
    [
        ("development", "/cases/new/manual", 200, ""),
        ("production", "/auth/login", 302, "/auth/login"),
    ],
)
def test_anonymous_route_access(
    app, monkeypatch, profile, case_redirect, admin_status, admin_redirect
):
    monkeypatch.setenv("FLASK_ENV", profile)
    monkeypatch.setenv("SECRET_KEY", token_hex(32))
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", app.config["SQLALCHEMY_DATABASE_URI"])
    client = create_app().test_client()

    assert client.get("/cases/").status_code == 200
    login_page = BeautifulSoup(client.get("/auth/login").data, "html.parser")
    csrf_token = login_page.select_one('meta[name="csrf-token"]')["content"]
    submission = client.post("/cases/new/manual", data={"csrf_token": csrf_token})
    assert submission.status_code == 302
    assert urlsplit(submission.location).path == case_redirect

    admin = client.get("/admin/")
    assert admin.status_code == admin_status
    assert urlsplit(admin.location or "").path == admin_redirect


@pytest.mark.parametrize(
    ("owns_world", "admin", "world_type", "allowed"),
    [(True, False, "user", True), (False, False, "user", False),
     (True, False, "system", False), (False, True, "system", True)],
)
def test_world_writes_use_model_permissions(app, owns_world, admin, world_type, allowed):
    from app import db
    from app.models.user import User
    from app.models.world import World

    app.config["ENVIRONMENT"] = "production"
    with app.app_context():
        owner = User("owner", "owner@example.invalid", "test-password")
        other = User("editor", "editor@example.invalid", "test-password", is_admin=admin)
        world = World(name="Original", creator=owner, data_type=world_type,
                      cases=[{"title": "Existing"}], rulesets=[{"name": "Existing"}])
        db.session.add_all([owner, other, world])
        db.session.commit()
        world_id = world.id

    client = app.test_client()
    login = client.post("/auth/login", data={
        "username": "owner" if owns_world else "editor", "password": "test-password"})
    assert login.status_code == 302
    path = f"/worlds/{world_id}"
    responses = [
        client.put(path, json={"name": "Edited"}),
        client.post(path + "/cases", json={"title": "New case"}),
        client.post(path + "/rulesets", json={"name": "New ruleset"}),
        client.delete(path + "/cases/0"),
        client.delete(path + "/rulesets/0"),
    ]
    assert [r.status_code for r in responses] == [200 if allowed else 403] * 5
    with app.app_context():
        world = db.session.get(World, world_id)
        assert world.name == ("Edited" if allowed else "Original")
        assert [case["title"] for case in world.cases] == ["New case" if allowed else "Existing"]
        assert [rule["name"] for rule in world.rulesets] == ["New ruleset" if allowed else "Existing"]


@pytest.mark.parametrize(
    ("next_page", "expected"),
    [
        ("/cases/?page=2", "/cases/?page=2"),
        ("http://localhost/cases/7", "/cases/7"),
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example/", "/"),
        ("\\\\evil.example/", "/"),
        ("/\t/evil.example/", "/"),
        ("http://localhost//evil.example/", "/"),
        ("javascript:alert(1)", "/"),
        ("cases/", "/"),
    ],
)
def test_login_redirects_only_within_the_site(app, next_page, expected):
    from urllib.parse import quote

    from app import db
    from app.models.user import User

    with app.app_context():
        db.session.add(User("redirector", "redirector@example.invalid", "test-password"))
        db.session.commit()

    response = app.test_client().post(
        "/auth/login?next=" + quote(next_page, safe=""),
        data={"username": "redirector", "password": "test-password"},
    )
    assert response.status_code == 302
    assert response.location == expected


def test_login_page_names_the_account_contact(client):
    body = client.get("/auth/login").get_data(as_text=True)
    assert "mailto:cr625@drexel.edu" in body


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
