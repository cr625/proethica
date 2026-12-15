# Service Health Dashboard

Choose **Full Status** on the administration dashboard for the status of PostgreSQL, Redis, Celery workers and the OntServe MCP server. **Refresh** requests the latest available results. The page also shows extracted cases, user activity and recent errors. [Open System Status](/health/status)

## Read a health response

| Endpoint | What it checks | How to interpret the response |
| --- | --- | --- |
| `/health` | The Flask application can answer a request. | HTTP 200 identifies the application and its environment. |
| `/health/ready` | A PostgreSQL query, a Redis ping, replies from Celery workers and a TCP connection to the MCP server. | HTTP 200 with `healthy` means all four checks passed. HTTP 200 with `degraded` means PostgreSQL responded and another check failed. HTTP 503 with `unhealthy` means the database check failed. |
| `/health/services` | The same four services, with details for each. | HTTP 200 means all checks passed. HTTP 503 identifies a degraded set of services. |
| `/health/demo` | Configured demo cases and their stored extraction prompts. | The response identifies which cases have data available for a demonstration. |

For readiness monitoring, read both the HTTP code and the `status` field. Each Flask worker caches readiness and service responses for 30 seconds after HTTP 200 and 10 seconds after other responses.

A successful Celery check means a worker answered an inspection request. Check the case's run record to see whether a particular job finished. A successful MCP check means the port accepted a connection. Query a class through OntServe when checking the ontology itself. [Pipeline Management](pipeline-management.md) · [Ontology Integration](ontology-integration.md)
