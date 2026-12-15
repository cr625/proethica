# Administration Guide

Sign in with an administrator account and open the dashboard to inspect service status, accounts and stored data. [Open the administration dashboard](/admin/)

| Dashboard control | What you can check |
| --- | --- |
| **Manage Users** | Account roles, recent logins and the records associated with a user. [User Management](user-management.md) |
| **Data Overview** | Counts of system and user data, including worlds, documents and guidelines. |
| **Full Status** | PostgreSQL, Redis, Celery and OntServe connectivity, recent activity and application errors. [Service Health Dashboard](health-dashboard.md) |

Use **Tools** > **Batch Processing** to inspect pipeline runs or **Batch Queue** to manage queued cases. **Prompt Editor** opens the extraction templates for administrators. Readers can inspect the same stored templates in **Prompt Viewer**. [Pipeline Management](pipeline-management.md) · [Prompt Editor](prompt-editor.md)

## Operating the application

For a new instance, start with the database restore and service setup. For the hosted instance, use the production guide to check the running services or rebuild the manual. [Installation](installation.md) · [Production Server](production-server.md)

The architecture guide follows an opinion from extraction to publication. The ontology guide identifies where the shared vocabulary and case records are stored. [System Architecture](architecture.md) · [Ontology Integration](ontology-integration.md) · [Settings](settings.md)
