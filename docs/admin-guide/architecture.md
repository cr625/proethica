# System Architecture

ProEthica keeps the source opinion, extraction prompts and records under review in PostgreSQL. A case commit publishes selected records to OntServe, where other cases can reuse their classes. The case pipeline shows the steps connecting the opinion to the published ontology. [Running Extractions](../analysis/running-extractions.md)

## Services and records

| Component | Responsibility |
| --- | --- |
| Flask | Serves the case corpus, review pages and administration tools. Gunicorn loads `wsgi:application` on the hosted instance. |
| ProEthica PostgreSQL database | Stores documents and sections, prompt templates and extraction prompts, staged RDF records (`TemporaryRDFStorage`), run state and the batch queue. pgvector supports similarity search. |
| Redis and Celery | Redis delivers tasks to a Celery worker. The worker records progress in PostgreSQL. A Beat scheduler retries eligible individual-case dispatches. |
| OntServe | Supplies ontology definitions over MCP and stores published classes and individuals in its PostgreSQL database and Turtle files. |

## Extraction Pipeline

Steps 1 and 2 extract contextual and normative components from Facts and Discussion separately. Step 3 extracts Actions, Events and temporal relations. Reconciliation compares records across passes. The first commit publishes selected entities. Step 4 relates them to the opinion's provisions, precedents, questions, conclusions and decision points. Its synthesis has a separate commit. [Nine-Component Framework](../concepts/nine-components.md) · [Pipeline Terminology](../concepts/terminology.md)

### LLM Request Flow

For a component such as Roles, ProEthica selects the case section and retrieves relevant class definitions. It resolves the template variables into system and user instructions and sends them to the model selected for that task. The extractor parses the response and stages candidate classes and individuals with the evidence supplied for them. The prompt record and staged entities are available for review before publication. [Prompt Editor](prompt-editor.md) · [Entity Review](../analysis/entity-review.md)

## Ontology Materialization and Conformance

### Verification Gate

Before the automated commit publishes a case, the verification gate compares the selected records with the opinion's Facts and Discussion.

1. It checks each supporting quotation against the opinion. A confident match to an existing class with verbatim evidence can skip model review. When a quotation is a paraphrase, the gate model proposes a source span. The gate accepts a replacement only when it can locate that span verbatim, and it updates the record's quotation fields.
2. Roles, States, Resources, Principles, Obligations, Constraints and Capabilities require a supporting quotation. A record with no quotation receives a span search. If the gate cannot confirm a span, it excludes the record. For temporal and Step 4 synthesis records, it checks available quotations and flags unsupported evidence for review.
3. For proposed Obligation and Constraint classes that require judgment, the gate model casts five votes on whether the definition asserts more than the opinion supports. Four or five votes for overreach exclude the class and its label variants from the commit, and three votes flag the class for review. Each Obligation or Constraint individual typed to an excluded class then receives five votes on its own statement, with the same thresholds. A retained individual keeps a class that the shared ontology already defines; when the excluded class was proposed in the same run, the individual takes the parent class recorded for it. A record of another component typed to an excluded class is excluded with it.
4. The gate writes the outcome to the record's review notes. Excluded records remain visible and deselected. Run provenance records corrections, exclusions, review flags and the gate model identifier. [Model Tiers](settings.md#model-tiers)

### Entity Matching and Canonicalization

The matcher looks for an existing OntServe class for each extracted concept. Reviewers can override a match with another class of the same core component type. ProEthica resolves the target type through the curated category map or the OntServe subclass hierarchy. This preserves the disjointness of the nine core components when a reviewer changes an assignment.

### Conformance Gate

OntServe checks the case Turtle against SHACL constraints with OWL-RL inference. Its deterministic Tier 0 repair can correct class assignments. ProEthica writes repaired Turtle when available and records the conformance result. Residual violations and an unavailable check appear in the commit result or logs. A completed commit can therefore still require ontology review. [Ontology Integration](ontology-integration.md)

### Edge Materialization

The commit writes relations as RDF triples. PROV-O derivation records identify the source fields from which the edges were drawn.

| Relations | What a reader can trace |
| --- | --- |
| `hasObligation`, `adheresToPrinciple`, `derivedFromPrinciple` | How a role relates to an obligation and which principle supports it. |
| `competesWith`, `prevailsOver`, `defeasibleUnder` | Which duties compete, which prevails and the conditions under which a duty can yield. |
| `concernsObligation`, `limitsScopeOf` | Which two duties a resolution without defeat settles and, for a specification, whose scope the Board limits. A review of the Board text recorded these links in the committed cases; the extraction does not write them. |

The ontology reference defines these properties. The Defeasibility view shows how they apply to a case. [Ontology Properties](../concepts/ontology-properties.md) · [Defeasibility View](../viewing/defeasibility.md)

## Python quality checks

GitHub Actions checks selected application modules with Ruff and mypy. To run the same checks, install `requirements-quality.txt` in a Python 3.12 environment and run `scripts/check_quality.sh`. The script lists the modules covered.
