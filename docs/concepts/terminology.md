# Pipeline Terminology

The case pipeline uses **step** for a stage of analysis and **phase** for part of Step 4. On the dashboard, **Pass 1** means contextual extraction and **Pass 2** means normative extraction. Both have separate **Facts** and **Discussion** results. To locate a record, identify the pass and the source section together. [Running Extractions](../analysis/running-extractions.md)

## Extraction and publication

| Pipeline stage | What ProEthica records |
| --- | --- |
| Step 1, **Contextual Framework** | Roles, States and Resources in each section. |
| Step 2, **Normative Requirements** | Principles, Obligations, Constraints and Capabilities in each section. |
| Step 3, **Temporal Dynamics** | Actions, Events, causal chains and temporal relations across Facts and Discussion together. |
| **Reconcile** | Decisions about merging duplicate entities across the extraction passes. |
| **Commit Entities** | The selected extraction records published to OntServe. |

An extraction produces candidate records for the nine component types. A commit publishes the selected records as ontology classes or case individuals. The pipeline has a separate **Commit Synthesis** after Step 4. [Nine-Component Framework](nine-components.md) · [Entity Review](../analysis/entity-review.md) · [Ontology Integration](../admin-guide/ontology-integration.md)

<span id="step-4-and-the-interactive-scenario"></span>

## Step 4 synthesis

The case pipeline runs seven phases to produce the whole-case synthesis.

| Phase | What to look for |
| --- | --- |
| 2A, **Provisions** | Code provisions and their connections to the case. |
| 2B, **Precedents** | Earlier opinions cited in the discussion. |
| 2C, **Questions & Conclusions** | Questions and conclusions from the Board, alongside questions and conclusions generated during analysis. |
| 2D, **Transformation** | A classification of how responsibilities or circumstances changed. |
| <span id="rich-analysis"></span>2E, **Rich Analysis** | Links from actions to duties, explanations of how questions arose and patterns in their resolution. |
| 3, **Decision Points** | Choices faced by the people in the case, with supporting facts and reasoning. |
| 4, **Narrative** | A timeline of case events and a narrative about the participants and the tensions they faced. |

Open **Synthesis** on a completed case to read the results across eight tabs. In **Q&C**, the **Board conclusion** and **Analytical** labels identify the source of each conclusion. [Viewing Extractions](../viewing/viewing-extractions.md)

When signed in, select **Whole-Case Synthesis** in the pipeline sidebar. Choose **Extraction** for the synthesis controls, **Review** for the entity review or **Full View** for the eight results tabs.

### Transformation labels

ProEthica assigns **Transfer** when responsibility shifts to another party and **Stalemate** when competing duties remain unresolved. **Oscillation** describes repeated shifts in responsibility. **Phase Lag** means later consequences reveal a duty that was unclear at the time of the decision. **Unclear** means the analysis could not identify a pattern. [Original terms in scenario design](../references.md#changes-in-strategic-scenarios)
