# Pipeline Management

Sign in as an administrator to queue cases, start a batch or change a run. Open **Tools** > **Batch Processing** to follow the progress of a run. [Monitor batch processing](../analysis/pipeline-automation.md#pipeline-dashboard)

## Queue Management

1. Open **Tools** > **Batch Queue**. Select the cases under **Available Cases**. You can filter the list by title.
2. Choose the processing options for the selected cases. **Commit to OntServe** publishes extracted entities. **Include Step 4: Synthesis and Analysis** runs the synthesis after extraction. Both are selected by default. With commits enabled, a full run first removes previously published entities from the OntServe ontology for that case.
3. Select **Add to Queue** and check that the cases appear under **Current Queue**. The queue skips cases already waiting or processing.
4. Select **Start Processing** and confirm. The dashboard opens so you can follow the runs. Each start processes up to ten waiting cases in sequence. Return to the queue to start the remaining cases after the batch finishes.

![Batch Queue with a case selected, the two processing options and the Start Processing control](../assets/images/screenshots/pipeline-queue-content.png)

The remove button beside a waiting case takes it out of the queue. **Clear** removes all waiting cases.

## Manage a run

| Action | Effect |
| --- | --- |
| **Cancel** under **Active Runs** | Marks the run cancelled and asks the worker to stop active work. |
| **Resume** beside a failed run | Restarts at the failed step using the progress already recorded. |
| **Reprocess** beside a finished or failed run | Clears the extracted entities and extraction prompts of the case and starts a fresh extraction; earlier runs are marked as superseded. A curated defeasibility record (model `curation:<review>`) is kept, and the next commit writes its edges again; when the new extraction lacks an obligation or state that the record names, the commit writes no defeasibility edges and logs the missing names. |

## Celery Integration

ProEthica saves an individual case run in PostgreSQL before sending it to Redis. If Redis is unavailable, the case request returns HTTP 202 and the run remains in `dispatch_pending`. One Celery Beat scheduler checks every minute for pending deliveries and for queued runs that a worker has not claimed within two and a half hours.

Start Beat in the application environment if the installation has no managed scheduler.

```bash
celery -A celery_config.celery beat --loglevel=info
```

After Redis returns, an operator can retry eligible deliveries immediately with `flask --app app retry-pipeline-dispatches`. [Service Health](health-dashboard.md)
