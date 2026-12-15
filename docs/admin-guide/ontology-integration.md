# Ontology Integration

ProEthica uses OntServe to look up classes during extraction and to publish reviewed case records. A candidate in Entity Review belongs to the ProEthica database. A published case has an OntServe record and a case ontology in Turtle. [Entity Review](../analysis/entity-review.md)

## Ontology Structure

### Ontology Layers

| Layer | What it represents | Files in the OntServe ontology directory |
| --- | --- | --- |
| Core | Nine pairwise-disjoint component types aligned to BFO, including Role, Obligation and Action. | `proethica-core.ttl`, with `proethica-foundation.ttl` for foundational terms and `proethica-shapes.ttl` for SHACL shapes. |
| Intermediate | Recurring concepts from professional ethics, such as `ProfessionalRole` and `PublicWelfarePrinciple`. The file also defines engineering roles such as `CivilEngineerRole`. | `proethica-intermediate.ttl` |
| Extended | Classes identified in case opinions, with their source case and section. Other cases can reuse these classes. | `proethica-intermediate-extended.ttl` |
| Case | Individuals and analysis records for a single opinion. The shared case vocabulary defines types such as `CodeProvisionReference`, `PrecedentCaseReference`, `EthicalQuestion`, `EthicalConclusion` and `CanonicalDecisionPoint`. | `proethica-case-N.ttl` for case `N` and `proethica-cases.ttl` for the shared analysis vocabulary. |

Classes in the Intermediate and Extended ontologies share the `proeth:` namespace. For example, an individual in one opinion can instantiate `CivilEngineerRole`, a subclass of `EngineerRole` in the Intermediate Ontology. The case file identifies that individual. The class definition is available to other opinions. [Nine-Component Framework](../concepts/nine-components.md) · [Ontology Properties](../concepts/ontology-properties.md)

On a class in OntServe, `iao:0000119` identifies the source of a definition where one is recorded. Related publications appear under `dcterms:source` and `dcterms:references`. [Core ontology](https://ontserve.ontorealm.net/ontology/proethica-core) · [Intermediate ontology](https://ontserve.ontorealm.net/ontology/proethica-intermediate)

## Follow a commit

1. During extraction and review, ProEthica queries OntServe by category for approved classes in the domain. A reviewer can select a class of the same component type or retain a proposed class for publication.
2. The commit writes selected individuals to the case ontology and publishes new shared classes to the Extended Ontology. OntServe registers the case ontology. ProEthica records the publication status of its staged entities.
3. On a versioned commit, OntServe assigns an `extraction_run_version` and supersedes earlier current individuals for the case. The `is_current` field identifies the current records. Changes to an existing class URI have a separate history in `concept_versions`. The case's Turtle file contains the latest graph.
4. An uncommit removes the case Turtle and its OntServe ontology registration and resets the publication flags in ProEthica. Shared classes remain available to the other cases that use them.

For quotation verification, class matching and the conformance check on the published graph, see the architecture guide. [Ontology Materialization and Conformance](architecture.md#ontology-materialization-and-conformance)

## Check an integration problem

| Symptom | Check |
| --- | --- |
| Class lists are empty | Check the MCP address, then request approved classes for the expected domain and component. For example, `get_entities_by_category` can retrieve `Role` in `engineering-ethics`. The health dashboard tests the TCP connection. |
| Review records exist but the published graph is missing | Inspect the case's commit result. Check database access to OntServe and write access to the configured ontology directory from the process that ran the commit. |
| A query returns earlier individuals | Check `extraction_run_version` and `is_current` in the OntServe concept records. For the current graph, open the Turtle file named for the numeric case ID in ProEthica. |

The MCP address, database connection and filesystem path can each be configured independently. [Settings](settings.md#ontserve) · [Service Health Dashboard](health-dashboard.md)
