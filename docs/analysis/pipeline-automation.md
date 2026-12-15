# Pipeline Automation

Administrators open **Tools** > **Batch Processing** to see which cases are waiting, what the workers are processing and how earlier runs ended.

## Pipeline Dashboard

- **Queued** counts cases waiting in the batch queue. **Active Runs** shows the current step for a case once its run is underway.
- **Recent Runs** lists the 20 most recent runs with their status, completed step count and commit status. Select **Details** beside a run to inspect its record. For a failed run, note the case ID, run ID and failed step when reporting the problem.
- The indicators at the top show whether Redis and Celery are available, how many workers responded and how many tasks are active.

![Batch Processing dashboard with queue counts and recent run details](../assets/images/screenshots/pipeline-dashboard-content.png)

## What a batch processes

With both queue options selected, a worker extracts the case components in Steps 1 through 3, reconciles them and commits them to OntServe. It then runs Step 4, including **Questions & Conclusions**, and commits the synthesis. [Step 4 phases](../concepts/terminology.md#step-4-synthesis)

Administrators can select cases, change the processing options and start a batch from **Manage Queue**. [Queue instructions](../admin-guide/pipeline-management.md#queue-management)
