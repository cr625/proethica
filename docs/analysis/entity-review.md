# Entity Review

Sign in and choose **Pipeline** > **Review** on a saved case. Under **All Extracted Entities**, the summary groups records by extraction pass. Choose **View Pass 1 Entities**, **View Pass 2 Entities** or **View Pass 3 Entities** to inspect the records behind a count.

![Entity summary with counts and links to the three extraction passes for one case](../assets/images/screenshots/entity-review-content.png)

## Compare a record with the opinion

For Pass 1 or 2, choose Facts or Discussion and find the component you want to check. Compare the label, definition and supporting quotation with that section of the opinion. For Pass 3, inspect the actions, events and their temporal relationships.

A class describes a concept that other cases can reuse. An individual represents an instance in this case. For a proposed OntServe match, check that its definition fits the record. The pass view labels a match with confidence of at least 0.90 **Auto-Linked**. Reviewers can search for another class within the same component type. An unpublished record can be removed from the review. Published records follow the case's commit and uncommit workflow. [Ontology Integration](../admin-guide/ontology-integration.md)

## Reconcile and commit

After Step 3, use the **Reconcile** row in the case pipeline to run automated reconciliation. The worker merges eligible exact duplicates within a component type and records the pairs. An interactive run pauses so you can inspect the result before continuing to **Commit Entities**.

Use **Reconcile** in the toolbar to inspect duplicate candidates and past merges. If **Run Reconciliation** reports an error there, start the automated pass from the **Reconcile** row in the case pipeline.

At commit, the verification gate checks supporting quotations against the opinion. An excluded record stays visible with the reason in its review notes. A review flag identifies a record that warrants judgment. The pipeline records a report for the run. [Verification Gate](../admin-guide/architecture.md#verification-gate)
