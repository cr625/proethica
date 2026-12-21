"""Centralized OntServe connection configuration.

Reads from environment variables (same source as Flask config).
No Flask app context required -- safe to use at module level and
in constructors.
"""

import os
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import sqlalchemy

_engine: sqlalchemy.Engine | None = None
_engine_pid: int | None = None
_engine_lock = Lock()


def _reset_engine_lock() -> None:
    # A thread holding the parent's lock may not exist in a prefork worker.
    global _engine_lock
    _engine_lock = Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_engine_lock)


def get_ontserve_db_config() -> dict[str, str]:
    """Pass explicit OntServe overrides to libpq and leave authentication to it."""
    from sqlalchemy.engine import make_url

    options: dict[str, str] = {}
    if configured := os.environ.get("ONTSERVE_DB_URL"):
        url = make_url(configured)
        if url.get_backend_name() != "postgresql":
            raise ValueError("ONTSERVE_DB_URL must identify a PostgreSQL database.")
        options.update(
            {
                k: str(v)
                for k, v in url.translate_connect_args(username="user", database="dbname").items()
            }
        )
        options.update({k: v if isinstance(v, str) else ",".join(v) for k, v in url.query.items()})
    options["dbname"] = os.environ.get("ONTSERVE_DB_NAME") or options.get("dbname", "ontserve")
    for key in ("user", "password", "host", "port"):
        value = os.environ.get(f"ONTSERVE_DB_{key.upper()}")
        if value:
            options[key] = value
    return options


def get_ontserve_db_url() -> str:
    """Encode libpq parameters, including socket paths and credentials, for SQLAlchemy."""
    from sqlalchemy.engine import URL

    options = get_ontserve_db_config()
    database = options.pop("dbname")
    username = options.pop("user", None)
    password = options.pop("password", None)
    if password and username is None:
        username = ""
    return URL.create(
        "postgresql", database=database, username=username, password=password, query=options
    ).render_as_string(hide_password=False)


def get_ontserve_engine() -> sqlalchemy.Engine:
    """Share one bounded OntServe pool across requests in each worker."""
    global _engine, _engine_pid
    with _engine_lock:
        pid = os.getpid()
        if _engine is not None and _engine_pid != pid:
            # Detach inherited connections without closing the parent's sockets.
            _engine.dispose(close=False)
            _engine = None
        if _engine is None:
            _engine = sqlalchemy.create_engine(
                get_ontserve_db_url(),
                pool_pre_ping=True,
                pool_recycle=300,
                pool_size=2,
                max_overflow=3,
            )
            _engine_pid = pid
        return _engine


def get_ontserve_base_path() -> Path:
    """Return filesystem path to the OntServe checkout.

    Resolution order:
      1. ``ONTSERVE_BASE_PATH`` env var (the configured source of truth), else
      2. discover it: walk up from this file to the workspace root that contains
         the sibling ``OntServe`` checkout.

    The discovery anchors on the thing being located (the ``OntServe`` directory)
    rather than a hard-coded ancestor depth, so it is independent of where this
    module lives in the package tree -- relocating it does not silently point at
    a non-existent path (as a ``parents[N]`` count would).
    """
    env = os.environ.get("ONTSERVE_BASE_PATH")
    if env:
        return Path(env)
    for ancestor in Path(__file__).resolve().parents:
        for name in ("OntServe", "ontserve"):
            candidate = ancestor / name
            # Require the ontologies dir so the app/services/ontserve
            # package itself is not mistaken for the checkout.
            if (candidate / "ontologies").is_dir():
                return candidate
    raise RuntimeError(
        "OntServe checkout not found in any parent directory; "
        "set ONTSERVE_BASE_PATH to its location."
    )


def get_ontserve_ontologies_path() -> Path:
    """Return the directory holding the curated OntServe ontology TTLs.

    Resolution order:
      1. ``ONTSERVE_ONTOLOGIES_PATH`` env var, else
      2. ``ontologies`` under :func:`get_ontserve_base_path`.

    This is the single source for TTL locations; callers must not derive
    the directory from their own file location, which encodes the
    development checkout layout and breaks where the checkout lives
    elsewhere (production: ``/opt/ontserve``).
    """
    env = os.environ.get("ONTSERVE_ONTOLOGIES_PATH")
    if env:
        return Path(env)
    return get_ontserve_base_path() / "ontologies"


def get_ontserve_mcp_url() -> str:
    """Return OntServe MCP server URL."""
    if url := os.environ.get("ONTSERVE_MCP_URL"):
        return url
    host = os.environ.get("ONTSERVE_MCP_HOST", "localhost")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = os.environ.get("ONTSERVE_MCP_PORT", "8082")
    return f"http://{host}:{port}"


def get_mcp_address(url: str) -> tuple[str, int]:
    parsed = urlsplit(url)
    if not parsed.hostname or parsed.scheme not in {"http", "https"}:
        raise ValueError("ONTSERVE_MCP_URL must be an HTTP or HTTPS URL with a host.")
    return parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


def get_ontserve_web_url() -> str:
    """Return OntServe web interface URL."""
    return os.environ.get("ONTSERVE_WEB_URL", "http://localhost:5003")
