# Running Extractions

Sign in and open **Pipeline** on a saved case to see which steps have finished and which can run next. The demo account can follow a run. To start one on the hosted site, use an account with write access.

## Run one case

1. Check the case's Facts and Discussion against the source opinion. Steps 1 and 2 extract each section separately.
2. Choose **Interactive** to inspect results between substeps, or **Auto** to advance as each substep finishes. Select **Run All** to begin. To run one available substep, use its run button in the table.
3. In interactive mode, open **Review** at a pause. Choose **Continue** to advance or **Stop** to end the run. **Overview** shows the steps for the case. **Reconcile** opens the duplicate review.

| Stage | What to inspect |
| --- | --- |
| Step 1 | Roles, States and Resources describe the people, circumstances and resources in the Facts and Discussion. |
| Step 2 | Principles, Obligations, Constraints and Capabilities record the normative claims in each section. |
| Step 3 | Actions, Events and temporal relations record what happened and in what order. |
| Reconciliation and commit | The worker merges eligible duplicates across passes. At commit it verifies evidence and publishes selected entities to OntServe. |
| Step 4 and synthesis commit | Seven substeps assemble the analysis, including cited provisions and precedents, questions and conclusions, decision points and the narrative. The synthesis has its own commit. |

## Review or repeat a step

Use **Review** to compare extracted records with the opinion. For a completed row that offers a rerun, open the preview and check which downstream results it would clear before confirming. [Entity Review](entity-review.md)

On a completed case, choose **Synthesis** > **Decisions** to inspect the choices and their supporting arguments. Administrators can queue multiple cases from **Tools** > **Batch Queue**. [Decision arguments and ethical tensions](../viewing/viewing-extractions.md#decision-arguments-and-ethical-tensions) · [Pipeline Automation](pipeline-automation.md)
