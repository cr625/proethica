"""Inventory the access decision and CSRF coverage for every Flask write rule."""
import inspect

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

AUTH_DECORATOR_NAMES = {
    "login_required",
    "auth_required_for_write",
    "auth_required_for_llm",
    "auth_required_for_create",
    "auth_optional",
    "admin_required_production",
    "development_only",
}

# These endpoints have their own account or participant-session contract.
KNOWN_UNGUARDED_WRITE_ENDPOINTS = {
    "auth.login": "Creates the caller's authenticated session.",
    "auth.register": "Registration is disabled and redirects to sign-in.",
    "study.preview_start": "Starts an isolated preview excluded from study analysis.",
    "study.enroll": "Consent starts a new participant session without an application account.",
    "study.orientation": "Records orientation for the participant's validated study code.",
    "study.retrospective": "Records answers for the participant's validated study session.",
    "study.submit_evaluation": "Records case evaluations within the participant's assigned session.",
}

# These public POSTs accept input for a lookup or redirect. Flask-WTF checks them too.
PUBLIC_READ_POSTS = {
    "annotations.annotate_text": "Matches text against existing case entities in memory.",
    "api_documents.search_documents": "Searches document chunks locally for visitors and demo accounts.",
    "doc_structure.search_similar_sections": "Searches sections locally for visitors and demo accounts.",
    "cases.get_related_cases": "Looks up cases matching selected triples.",
    "cases.dummy_edit_triples": "Redirects to the case edit form.",
    "cases.dummy_edit_triples_alt": "Alternate redirect to the same form.",
    "doc_structure.generate_term_links": "Reports that term generation moved to OntServe.",
    "prompt_editor.render_template_with_case": "Renders a stored prompt for the public viewer.",
    "prompt_editor.resolve_template_variables": "Reads values for the public prompt viewer.",
}


def _source_decorators(func):
    """Decorator names on the original view function, through wrappers."""
    original = func
    seen = set()
    while hasattr(original, "__wrapped__") and id(original.__wrapped__) not in seen:
        seen.add(id(original))
        original = original.__wrapped__
    try:
        source = inspect.getsource(original)
    except (OSError, TypeError):
        return set()
    return {name for name in AUTH_DECORATOR_NAMES if f"@{name}" in source}


def test_every_write_route_has_an_auth_decision():
    from app import create_app

    app = create_app("testing")
    unguarded = set()
    public_reads = set()
    for rule in app.url_map.iter_rules():
        if not (rule.methods & WRITE_METHODS):
            continue
        view = app.view_functions[rule.endpoint]
        if getattr(view, "_proethica_auth_guard", None) == "optional":
            public_reads.add(rule.endpoint)
        if getattr(view, "_proethica_auth_guard", None):
            continue
        if _source_decorators(view):
            continue
        unguarded.add(rule.endpoint)

    assert public_reads == PUBLIC_READ_POSTS.keys()
    new_unguarded = unguarded - KNOWN_UNGUARDED_WRITE_ENDPOINTS.keys()
    assert not new_unguarded, (
        "Write routes without an authentication decorator or a registry "
        f"entry in KNOWN_UNGUARDED_WRITE_ENDPOINTS: {sorted(new_unguarded)}. "
        "Add an environment_auth/login_required decorator, or record the "
        "endpoint in the registry with a reason."
    )
    stale = KNOWN_UNGUARDED_WRITE_ENDPOINTS.keys() - unguarded
    assert not stale, (
        f"Registry entries that are now guarded and must be removed: "
        f"{sorted(stale)}"
    )


def test_production_write_rules_require_csrf(monkeypatch):
    from secrets import token_hex
    from app import create_app

    monkeypatch.setenv("SECRET_KEY", token_hex(32))
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")
    app = create_app("production")
    assert app.config["WTF_CSRF_ENABLED"] and app.config["WTF_CSRF_CHECK_DEFAULT"]
    assert WRITE_METHODS <= app.config["WTF_CSRF_METHODS"]
    assert not app.csrf._exempt_blueprints and not app.csrf._exempt_views
