#!/usr/bin/env python
"""
ProEthica Flask Application Entry Point
"""

import os
import sys
import logging
import subprocess
import socket
from pathlib import Path

logger = logging.getLogger(__name__)

def check_mcp_server(host='localhost', port=8082):
    """Check if OntServe MCP server is running."""
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def check_redis(host='localhost', port=6379, db=1):
    """Check if Redis is running and accessible."""
    try:
        import redis
        r = redis.Redis(host=host, port=port, db=db, socket_timeout=2)
        r.ping()
        info = r.info('server')
        return True, info.get('redis_version', 'unknown')
    except ImportError:
        return False, "redis library not installed"
    except Exception as e:
        return False, str(e)


def check_celery_worker():
    """Check if Celery worker is running."""
    try:
        # Check for celery process
        result = subprocess.run(
            ['pgrep', '-f', 'celery.*worker'],
            capture_output=True,
            timeout=5
        )
        return result.returncode == 0
    except Exception:
        return False


def check_pipeline_services():
    """Check all pipeline-related services and log their status."""
    logger.info("=" * 50)
    logger.info("Pipeline Service Status Check")
    logger.info("=" * 50)

    # Check Redis
    redis_ok, redis_info = check_redis()
    if redis_ok:
        logger.info(f"  Redis: Connected (v{redis_info})")
    else:
        logger.warning(f"  Redis: NOT CONNECTED - {redis_info}")
        logger.warning("    Pipeline automation will not work without Redis!")
        logger.warning("    Start Redis with: sudo service redis-server start")

    # Check Celery (warning only - it might start later)
    celery_ok = check_celery_worker()
    if celery_ok:
        logger.info("  Celery: Worker running")
    else:
        logger.info("  Celery: No worker detected (start separately if needed)")
        logger.info("    Start Celery with: celery -A celery_config worker --loglevel=info")

    logger.info("=" * 50)

    return redis_ok

def start_mcp_server(host, port):
    """Start the local MCP service with the interpreter from its OntServe checkout."""
    from app.services.ontserve.ontserve_config import get_ontserve_base_path

    pid_file = Path(__file__).parent / ".mcp_server.pid"
    try:
        if check_mcp_server(host, port):
            return True
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text().strip())
                if pid <= 0:
                    raise ValueError("Invalid PID")
                os.kill(pid, 0)
            except (ProcessLookupError, ValueError):
                pid_file.unlink(missing_ok=True)
            else:
                logger.warning("MCP process %s is alive but is not listening at %s:%s", pid, host, port)
                return False

        root = get_ontserve_base_path().resolve()
        server = root / "servers" / "mcp_server.py"
        if not server.is_file():
            logger.error("OntServe MCP server script missing at %s", server)
            return False
        override = os.environ.get("ONTSERVE_PYTHON")
        candidates = ([Path(override).expanduser().absolute()] if override else
                      [root / name / "bin" / "python" for name in ("venv-ontserve", "venv", ".venv")])
        python = next((path for path in candidates if path.is_file() and os.access(path, os.X_OK)), None)
        if python is None:
            logger.error("Could not find the OntServe interpreter. Set ONTSERVE_PYTHON or install its environment in %s", root)
            return False

        logger.info("Starting OntServe MCP at %s:%s using %s", host, port, python)
        process = subprocess.Popen(
            [str(python), str(server)], cwd=root, stdout=subprocess.DEVNULL,
            env={**os.environ, "ONTSERVE_HOST": host, "ONTSERVE_MCP_PORT": str(port)},
            start_new_session=True,
        )
        pid_file.write_text(str(process.pid))
        for _ in range(10):
            try:
                code = process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                if check_mcp_server(host, port):
                    logger.info("OntServe MCP is listening at %s:%s (PID %s)", host, port, process.pid)
                    return True
                continue
            if pid_file.exists() and pid_file.read_text().strip() == str(process.pid):
                pid_file.unlink(missing_ok=True)
            logger.error("OntServe MCP exited with code %s before listening at %s:%s", code, host, port)
            return False
        logger.warning("OntServe MCP process %s is still starting at %s:%s after 10 seconds", process.pid, host, port)
    except (OSError, RuntimeError) as exc:
        logger.error("Could not start OntServe MCP: %s", exc)
    return False


def _maybe_listen_debugpy():
    """Opt-in debugger endpoint: set DEBUGPY_PORT (e.g. 5678) and a debugpy
    socket opens for VS Code's 'Attach: ProEthica' configuration. Attach AFTER
    the app is warm, so breakpoints never fire during startup or page-assembly
    churn; explicit debugpy.breakpoint() markers in code are no-ops until a
    client attaches. Under the Werkzeug reloader only the serving CHILD listens
    (the master would otherwise steal the port and breakpoints would land in
    the wrong process); each reload restarts the child, so re-attach after an
    edit. Set DEBUGPY_NO_RELOADER=1 when running with the reloader disabled."""
    port = os.environ.get('DEBUGPY_PORT')
    if not port:
        return
    serving_process = (os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
                       or os.environ.get('DEBUGPY_NO_RELOADER') == '1')
    if not serving_process:
        return
    try:
        import debugpy
        debugpy.listen(('127.0.0.1', int(port)))
        logger.info(f"debugpy listening on 127.0.0.1:{port} -- attach from VS Code any time")
    except Exception as e:  # never let the debug convenience break a start
        logger.warning(f"debugpy listen skipped: {e}")


def main():
    """Start the development server with the configured service addresses."""
    from app import create_app
    from app.services.ontserve.ontserve_config import get_mcp_address

    try:
        app = create_app()
        debug = os.environ.get("DEBUG", str(app.debug)).lower() == "true"
        if app.config["ENVIRONMENT"] == "production" and not app.config.get("PRODUCTION_SIMULATION"):
            debug = False
        if app.config["ENVIRONMENT"] == "development":
            _maybe_listen_debugpy()

        if not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
            check_pipeline_services()
            if os.environ.get("SKIP_MCP", "false").lower() != "true":
                mcp_host, mcp_port = get_mcp_address(app.config["ONTSERVE_MCP_URL"])
                if not check_mcp_server(mcp_host, mcp_port):
                    logger.warning("OntServe MCP is unavailable at %s:%s", mcp_host, mcp_port)
                    if (mcp_host in {"localhost", "127.0.0.1", "::1"}
                            and os.environ.get("AUTO_START_MCP", "false").lower() == "true"):
                        start_mcp_server(mcp_host, mcp_port)

        host = os.environ.get("FLASK_HOST", "127.0.0.1")
        port = int(os.environ.get("FLASK_PORT", 5000))
        
        # Log startup information
        logger.info(f"Starting ProEthica application...")
        logger.info(f"Debug mode: {debug}")
        logger.info(f"Host: {host}")
        logger.info(f"Port: {port}")
        
        # Run the Flask development server
        app.run(
            host=host,
            port=port,
            debug=debug,
            use_reloader=debug,
            use_debugger=debug and app.config["ENVIRONMENT"] == "development",
            exclude_patterns=[
                "*/tests/*",
                "*/docs-internal/*",
                "*/backups/*",
                "*.tmp.*",
            ] if debug else None,
        )
        
    except ImportError as e:
        logger.error(f"Failed to import required modules: {e}")
        logger.error("Please ensure all dependencies are installed: pip install -r requirements.txt")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Failed to start application: {e}")
        logger.error("Check your configuration and database settings")
        sys.exit(1)

if __name__ == '__main__':
    main()
