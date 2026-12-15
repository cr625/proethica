"""Flask configuration profiles and environment loading."""

import os
from functools import cache
from pathlib import Path

from dotenv import load_dotenv


@cache
def load_environment():
    load_dotenv(Path(__file__).with_name(".env"))


class Config:
    SECRET_KEY = "dev-secret-key-change-in-production"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}
    WTF_CSRF_ENABLED = True
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ENABLE_EXTERNAL_MCP_ACCESS = True
    USE_DATABASE_LANGEXTRACT_EXAMPLES = True
    ENABLE_ONTOLOGY_DRIVEN_LANGEXTRACT = True
    MOCK_LLM_ENABLED = False
    MONITOR_ENABLED = True
    ANONYMOUS_MODE = False
    VALIDATION_STUDY_OPEN = False
    ALERT_EMAIL_ENABLED = False
    ALERT_SMTP_PORT = 587
    ALERT_RATE_LIMIT = 300
    ALERT_SMTP_HOST = ""
    ALERT_SMTP_USER = ""
    ALERT_SMTP_PASS = ""
    ALERT_EMAIL_FROM = "alerts@proethica.org"
    ALERT_EMAIL_TO = ""
    HEALTHCHECKS_PING_URL = ""
    OPENAI_API_KEY = None
    ANTHROPIC_API_KEY = None
    ONTSERVE_WEB_URL = "http://localhost:5003"


class DevelopmentConfig(Config):
    DEBUG = True
    ENVIRONMENT = "development"
    TEMPLATES_AUTO_RELOAD = True


class ProductionConfig(Config):
    DEBUG = False
    ENVIRONMENT = "production"
    ONTSERVE_WEB_URL = "https://ontserve.ontorealm.net"


class TestingConfig(Config):
    TESTING = True
    ENVIRONMENT = "testing"
    WTF_CSRF_ENABLED = False


class ProductionSimulationConfig(Config):
    """Use production authentication with local development services."""

    DEBUG = True
    ENVIRONMENT = "production"
    PRODUCTION_SIMULATION = True


config = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "production-simulation": ProductionSimulationConfig,
    "default": DevelopmentConfig,
}


def _database_uri(app):
    if app.testing:
        return (
            os.environ.get("TEST_DATABASE_URL")
            or "postgresql://postgres@localhost:5432/ai_ethical_dm_test"
        )
    uri = os.environ.get("SQLALCHEMY_DATABASE_URI") or os.environ.get("DATABASE_URL")
    if not uri and app.config["ENVIRONMENT"] == "production":
        raise RuntimeError("Set SQLALCHEMY_DATABASE_URI or DATABASE_URL for production.")
    return uri or "postgresql://postgres@localhost:5432/ai_ethical_dm"


def configure_app(app, config_name, default_config_name):
    load_environment()
    from app.services.ontserve.ontserve_config import get_ontserve_mcp_url

    name = (
        config_name if config_name is not None else os.environ.get("FLASK_ENV", default_config_name)
    )
    if name not in config:
        raise ValueError(f"Unknown Flask configuration {name!r}. Choose from {', '.join(config)}.")
    app.config.from_object(config[name])

    for key in (
        "SECRET_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "ONTSERVE_WEB_URL",
        "ALERT_SMTP_HOST",
        "ALERT_SMTP_USER",
        "ALERT_SMTP_PASS",
        "ALERT_EMAIL_FROM",
        "ALERT_EMAIL_TO",
        "HEALTHCHECKS_PING_URL",
    ):
        app.config[key] = os.environ.get(key, app.config[key])
    for key in (
        "USE_DATABASE_LANGEXTRACT_EXAMPLES",
        "ENABLE_ONTOLOGY_DRIVEN_LANGEXTRACT",
        "MOCK_LLM_ENABLED",
        "MONITOR_ENABLED",
        "ANONYMOUS_MODE",
        "VALIDATION_STUDY_OPEN",
        "ALERT_EMAIL_ENABLED",
    ):
        if key in os.environ:
            app.config[key] = os.environ[key].lower() == "true"
    for key in ("ALERT_SMTP_PORT", "ALERT_RATE_LIMIT"):
        app.config[key] = int(os.environ.get(key, app.config[key]))

    if app.testing:
        app.config["ANONYMOUS_MODE"] = False
        app.config["VALIDATION_STUDY_OPEN"] = True
    if app.config["ENVIRONMENT"] == "production":
        if app.config["SECRET_KEY"].strip() in {
            "",
            Config.SECRET_KEY,
            "dev-secret-change-in-production",
            "<generate-a-strong-random-key>",
            "your-secret-key-here",
        }:
            raise RuntimeError("Configure a private SECRET_KEY for production.")
    elif not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = Config.SECRET_KEY

    app.config["SQLALCHEMY_DATABASE_URI"] = _database_uri(app).replace(r"\x3a", ":")
    app.config["ONTSERVE_MCP_URL"] = get_ontserve_mcp_url()
