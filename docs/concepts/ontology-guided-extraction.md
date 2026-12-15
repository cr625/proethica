# Ontology-Guided Extraction

ProEthica uses ontology definitions to tell the extraction model which component it should look for in an opinion. You can trace the result from the source text to the model response and then to the published ontology. In Case 24-1, that comparison explains how the analysis represents Engineer L's decision to notify a client about a runoff risk. [Read the source opinion](/cases/8)

## Ontology content in the prompt

| Source | What it contributes to an Action prompt |
| --- | --- |
| Core class definition (`iao:0000115`) and editor note (`iao:0000116`) | An Action is a deliberate intervention. The instructions distinguish the intervention from an Event such as heavy rainfall. |
| Disjoint component classes (`owl:AllDisjointClasses`) | Directions for assigning a duty, condition or competence to the corresponding extraction pass. |
| Scope note (`skos:scopeNote`) | Guidance on which details belong to the case individual. |
| SHACL property shape (`ActionPropertyShape`) | Fields for the current Action extractor, including the agent, intended outcome and temporal marker. |

The model proposes a record from the source passages. ProEthica stages the result for review. At commit, the system checks the evidence and resolves references to other case individuals. [Entity Review](../analysis/entity-review.md) · [Verification and conformance](../admin-guide/architecture.md#ontology-materialization-and-conformance)

## Trace Risk Notification in Case 24-1

1. **Read the opinion.** The **Risk Notification** Action comes from the second phase of the project. After work resumes, Engineer L conducts further studies and tells Client X about the runoff risk. The Board distinguishes this notification from the engineer's earlier silence when the risk was still unquantified. [NSPE opinion, Facts and Conclusions](https://www.nspe.org/career-growth/ethics/board-ethical-review-cases/balancing-client-directives-public-welfare)
2. **Inspect the response.** Choose **Provenance**, select **Step 3: Temporal** and expand **LLM Response** on the **Actions** card. The record from 7 July 2026 (activity 5835) includes the Action label, agent, source passages and two proposed State transitions. The model returned **Risk Disclosed to Client** for `initiates` and **Undisclosed Unquantified Risk Concern** for `terminates`. Expand **LLM Prompt** to see the instructions for that run. [Open the provenance record](/scenario_pipeline/case/8/provenance?step=3)
3. **Inspect the published individual.** In OntServe, **Risk Notification** has an `isPerformedBy` link to **Engineer L**, a `time:hasTime` link to an instant and `fulfillsObligation` links to three duties. These include the risk disclosure duty. The two proposed State names appear as `initiatesText` and `terminatesText` literals. A State transition is a graph edge when the subject and the State are linked by `initiates` or `terminates`. [Risk Notification in OntServe](https://ontserve.ontorealm.net/entity/proethica-case-8/Risk_Notification) · [Ontology Properties](ontology-properties.md#fluent-and-temporal-relations)

To compare the analysis with what the Board concluded, open **Synthesis** > **Q&C** on the case and read the entries marked **Board conclusion**. [Viewing Extractions](../viewing/viewing-extractions.md)
