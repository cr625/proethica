# Installation and Deployment

Use Python 3.12 or later, PostgreSQL with the matching pgvector extension, and Redis. A working installation also needs a ProEthica database backup, the corresponding OntServe database and ontology files, and credentials for the model provider used for extraction. The examples below assume a shell in the ProEthica checkout.

## Install Python dependencies

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
(umask 022 && python -m nltk.downloader punkt punkt_tab stopwords)
```

NLTK refuses to load data from a directory that other accounts can write to. The `umask 022` keeps the downloaded data private to its owner. For an existing data directory that is group-writable, run `chmod -R go-w ~/nltk_data` and download the three packages again.

## Restore the application data

1. Install the pgvector package for your PostgreSQL server version. Arrange for the `vector` extension to be available in the target database. Use a **new, empty database** for a full restore.
2. Restore a complete ProEthica backup that includes the study tables at revision 7 or later. The ORM models cover only part of the application schema. For a PostgreSQL custom-format backup, run the following as the database owner, substituting your database name and backup path.

    ```bash
    createdb proethica_local
    pg_restore --exit-on-error --no-owner --no-acl --dbname=proethica_local /path/to/proethica.dump
    ```

3. Set `SQLALCHEMY_DATABASE_URI` to the restored database in the process environment or the checkout's `.env`. For example, `postgresql:///proethica_local` uses the local PostgreSQL connection settings. Use `FLASK_ENV=development` for a local instance. A production instance also requires a private `SECRET_KEY`.
4. Apply the schema revisions, ensure the initial section prompts exist and check the text resources. The restored data supplies the corpus and the extraction templates used in the prompt editor.

    ```bash
    flask --app app upgrade-schema
    flask --app app seed-prompts
    flask --app app verify-nltk
    ```

## Connect OntServe

Restore the matching OntServe database and Turtle files using the OntServe checkout. Configure `ONTSERVE_DB_URL` for database access and `ONTSERVE_BASE_PATH` for the checkout. Set `ONTSERVE_ONTOLOGIES_PATH` if the files are outside its `ontologies/` directory. The application and worker need write access there to publish cases. [Ontology Integration](ontology-integration.md)

Start the OntServe MCP server from the OntServe checkout in its own Python environment with `ONTSERVE_HOST=127.0.0.1 python servers/mcp_server.py` for a local installation. ProEthica connects to `http://localhost:8082` by default. For local development, `AUTO_START_MCP=true` lets `run.py` start the configured loopback server when needed. [Settings](settings.md)

## Start and check the instance

Start Redis on port 6379. In separate terminals with the ProEthica environment active and the same settings loaded, run each command below.

```bash
celery -A celery_config.celery worker --loglevel=info
celery -A celery_config.celery beat --loglevel=info
python run.py
```

The worker processes case and batch jobs. Run one Beat scheduler per installation for dispatch recovery. The development server defaults to port 5000. Set `FLASK_PORT` to select another port. Open `/health/ready` and read the service results, then open a restored case to check its sections. Run `mkdocs build --strict` from the ProEthica checkout to make the manual available at `/docs/`. [Service Health Dashboard](health-dashboard.md) · [Production Server](production-server.md)
