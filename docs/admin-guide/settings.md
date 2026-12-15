# Settings

ProEthica loads settings from the process environment and the checkout's `.env`. A value set in the process environment takes precedence. Give the web process and Celery workers the same database, model and OntServe settings. Restart the affected services after changing their environment.

## Application and database

| Setting | Use |
| --- | --- |
| `FLASK_ENV` | Select `development` for local work or `production` for a hosted instance. |
| `SQLALCHEMY_DATABASE_URI` | Connect to the ProEthica PostgreSQL database. `DATABASE_URL` supplies the fallback. Production requires an explicit connection. |
| `TEST_DATABASE_URL` | Select a separate, disposable PostgreSQL database for the test suite, which recreates application tables. |
| `FLASK_PORT` | Set the port for `python run.py`. The development default is 5000. |

Celery uses Redis at `redis://localhost:6379/1` for both the broker and the result backend. The worker handles extraction jobs. One Beat scheduler checks for pending dispatches every minute. [Pipeline Management](pipeline-management.md#celery-integration)

## Model Tiers

| Tier | Role | Default model identifier |
| --- | --- | --- |
| Powerful | Component and relational extraction, plus parts of Step 4 synthesis | `claude-fable-5-1` |
| Default | Much of Step 4 synthesis and prompt-editor test runs | `claude-sonnet-5-5` |
| Fast | Small classification tasks such as assigning subject tags | `claude-haiku-5-5` |
| Gate | Evidence verification and judgments about proposed classes | `claude-opus-5-5` |

For calls that resolve models by tier, `LLM_POWERFUL_REF`, `LLM_DEFAULT_REF`, `LLM_FAST_REF` and `LLM_GATE_REF` accept a provider-qualified identifier such as `anthropic:claude-sonnet-5-5`. Each takes precedence over its corresponding `CLAUDE_<TIER>_MODEL` setting. Supply the credentials for the chosen provider in the service environment.

The automated commit reads `CLAUDE_GATE_MODEL` directly. Its voting thresholds were calibrated with Opus 4.8. When changing the judge, compare decisions on the same cases, and use the model identifier recorded in run provenance to interpret the results. [Verification Gate](architecture.md#verification-gate)

## Embedding Providers

`LOCAL_EMBEDDING_MODEL` defaults to `all-MiniLM-L6-v2`, which produces 384-dimensional vectors. Set `EMBEDDING_PROVIDER_PRIORITY` to a comma-separated list for provider-enabled requests, for example `local,openai`. The service tries local embeddings first when no hosted key is configured. `DISABLE_LOCAL_EMBEDDINGS=true` disables the local model.

Public case searches use the local embedding path. Hosted embeddings are available on an explicit search submission by a signed-in user with write access. When changing a corpus embedding model, plan to regenerate the stored vectors used for comparison. Query and corpus vectors need the same embedding space and dimensions.

## OntServe

`ONTSERVE_MCP_URL` sets the MCP server address. Otherwise `ONTSERVE_MCP_HOST` and `ONTSERVE_MCP_PORT` default to `localhost` and `8082`. `ONTSERVE_DB_URL` configures the separate ontology database. The `ONTSERVE_DB_NAME`, `ONTSERVE_DB_HOST`, `ONTSERVE_DB_PORT`, `ONTSERVE_DB_USER` and `ONTSERVE_DB_PASSWORD` variables override individual fields. The database name defaults to `ontserve`. PostgreSQL's libpq supplies unset connection settings.

`ONTSERVE_BASE_PATH` identifies the OntServe checkout. `ONTSERVE_ONTOLOGIES_PATH` overrides its default `ontologies/` directory. [Ontology Integration](ontology-integration.md)

## Security Settings

Production requires a private `SECRET_KEY` for sessions and form protection. Browser writes use CSRF protection in development and production. On the hosted application, a case-editing account can start extractions and an administrator can edit prompt templates or manage the queue. The demo role is read-only in every environment.
