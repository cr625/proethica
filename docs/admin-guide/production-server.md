# Production Server

The hosted installation runs from `/opt/proethica`. Nginx forwards web requests to Gunicorn on loopback port 5000. Gunicorn loads `wsgi:application`. A Celery worker processes extraction jobs, and a single Celery Beat scheduler handles dispatch recovery.

## Check the services

From the deployment account, check the two system services and the account's Beat user service. The user service runs with lingering enabled so it can continue after logout.

```bash
systemctl is-active proethica proethica-celery
systemctl --user is-active proethica-celery-beat
curl -fsS https://proethica.org/health/ready
```

Read the JSON `status` and the individual service results. A degraded instance can still return HTTP 200. If cases are waiting, check the active workers and the case's run record. [Service Health Dashboard](health-dashboard.md) · [Pipeline Management](pipeline-management.md)

## Publish a documentation update

For a documentation-only release, update the server's clean `main` checkout to the reviewed commit and build the manual with the installation's virtual environment.

```bash
cd /opt/proethica
git pull --ff-only origin main
venv/bin/mkdocs build --strict
```

Flask serves the generated `site/` directory at `/docs/`. The new pages are available as soon as the build finishes. Open a changed page at the public address, follow one of its links and search for a revised term. The web service, worker and scheduler can keep running throughout the update.

## Application and data changes

For a code release, install any changed Python dependencies in `/opt/proethica/venv`. Apply pending database revisions with `venv/bin/flask --app app upgrade-schema` when the release requires them. Reload the services affected by the code or configuration change and check readiness.

For a new host or a recovery, restore the ProEthica and OntServe databases together with the corresponding ontology files. The installation guide covers the restore order, pgvector and the database connection settings. [Installation](installation.md) · [Settings](settings.md)
