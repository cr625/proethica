# Ontology Properties

An OWL object property connects two individuals. In Case 24-1, **Risk Notification** `isPerformedBy` **Engineer L** and `fulfillsObligation` **Engineer L Risk Disclosure Duty**. Follow the object to inspect its type and supporting evidence. A text field such as `initiatesText` records an extracted phrase. [Risk Notification in OntServe](https://ontserve.ontorealm.net/entity/proethica-case-8/Risk_Notification) · [Extraction example](ontology-guided-extraction.md)

The tables use the local names of properties. In OntServe, `proeth-core:` denotes the core vocabulary, `proeth:` the intermediate vocabulary and `proeth-cases:` the synthesis vocabulary. [Core](https://ontserve.ontorealm.net/ontology/proethica-core) · [Intermediate](https://ontserve.ontorealm.net/ontology/proethica-intermediate) · [Case analysis](https://ontserve.ontorealm.net/ontology/proethica-cases)

## Normative relations

| From | Property | To |
| --- | --- | --- |
| Role | `hasObligation`, `adheresToPrinciple` | Obligation, Principle respectively |
| Obligation | `derivedFromPrinciple`, `requiresCapability` | Principle, Capability respectively |
| Action | `guidedByPrinciple` | Principle |
| Action | `fulfillsObligation`, `violatesObligation` or `raisesObligation` | The duty fulfilled, breached or brought into play |
| Constraint | `prohibitionFormOf`, `boundsObligation` | An Obligation of the same agent: the duty that states the same requirement, or the duty whose scope, time, trigger or manner the Constraint states |

The three Action properties are pairwise disjoint. For a particular Action and Obligation, at most one can hold. An Action can fulfill one duty and raise another.

## Actor relations

An Agent bears a Role (`hasRole`), performs an Action (`performsAction`) and can possess a Capability (`hasCapability`). Their inverse properties are `isRoleOf`, `isPerformedBy` and `possessedBy`. Follow `obligatedParty` from a duty to its bearer and `constrainedEntity` from a prohibition to the Agent it limits.

Other properties identify who a State `affects`, who invoked a Principle (`invokedBy`), and who cited or had access to a Resource (`citedByAgent`, `availableTo`).

Between Roles, `hasClient` points from provider to client, `employedBy` from employee to employer and `reviewsWorkOf` from reviewer to the Role whose work is under review. The inverse is `workReviewedBy`. The peer relation `professionalPeerOf` is symmetric.

The intermediate property `owesDutyToward` connects a ProfessionalRole to a PublicInterest. The core vocabulary includes `relatedTo` for relationships without a more specific classification.

## Fluent and temporal relations

| From | Property | To |
| --- | --- | --- |
| Action or Event | `initiates`, `terminates` | The State that begins or ends |
| State | `activatedByEvent`, `terminatedByEvent` | The Event recorded as the trigger or endpoint |
| State | `activatesObligation`, `activatesConstraint` | The duty or boundary in force under that condition |
| Event | `causedByAction` | The Action identified as its cause |
| CausalChain | `cause`, `effect`, `responsibleAgent` | The cause, effect and Agent identified in the causal analysis |
| TemporalRelation | `fromEntity`, `toEntity` | The two Actions or Events whose timing is compared |

An Action or Event can also have a `time:hasTime` link to an instant or interval. Temporal ordering and causal attribution are separate claims. [Time Ontology in OWL](https://www.w3.org/TR/owl-time/)

## Provision relations

| From | Property | To |
| --- | --- | --- |
| Guideline | `containsProvision` | CodeProvision. The inverse is `partOfGuideline`. |
| CodeProvision | `establishes` | Principle, Obligation or Constraint. The inverse is `establishedBy`. |
| Information content entity | `citesProvision` | CodeProvision cited as authority |
| ProfessionalRole | `governedByCode` | EthicalCode |

## Analysis-record relations

Step 4 uses these properties to connect the synthesis to its evidence. In **Q&C**, use the conclusion label to distinguish a Board finding from an analytical conclusion. Both can answer a question. [Viewing Extractions](../viewing/viewing-extractions.md)

| From | Property | To |
| --- | --- | --- |
| EthicalConclusion | `answersQuestion` | EthicalQuestion |
| EthicalQuestion | `extendsQuestion` | The question it develops |
| QuestionEmergence | `explainsQuestion` | The question whose origin the analysis explains |
| ResolutionPattern | `describesResolutionOf` | EthicalConclusion |
| ResolutionPattern | `concernsObligation`, `limitsScopeOf` | The two obligations of the same agent that a resolution without defeat settles, and for a specification the one whose scope the Board limits. [Defeasibility View](../viewing/defeasibility.md#resolved-without-defeat) |
| CodeProvisionReference | `referencesProvision`, `appliesTo` | The Code provision and a case individual to which it applies |
| CausalNormativeLink | `analyzesAction` | Action |
| DecisionPoint | `decidesQuestion`, `addressesQuestion`, `alignsWithConclusion` | The questions and conclusion associated with the choice |
| DecisionPoint | `involvesObligation`, `involvesAction`, `involvesConstraint`, `decidedByAgent` | The duty, act, boundary and decision maker |

## Defeasibility relations

Follow the three relations in Case 24-1. The watershed safety duty `competesWith` the faithful agent duty, and both duties bind Engineer L. The safety duty `prevailsOver` the faithful agent duty. From the faithful agent duty, the duty that gives way, `defeasibleUnder` points to the State named **Unsafeguarded Project Failure Risk**, in which Client X insists on proceeding without the protective measures Engineer L identified. Competition is symmetric, and no duty competes with itself. Precedence has a direction and implies competition. [Obligation Conflicts in Case 24-1](/cases/8/defeasibility)

## Deprecated properties

Older graphs can contain `hasState`, `triggersEvent`, `refersToDocument` or `hasTemporalRelation`. Look for `initiates` or `terminates` for State changes, `causedByAction` for the cause of an Event, and `fromEntity` and `toEntity` for temporal endpoints. The core ontology also reserves `usesResource`, `constrainedBy` and `realizesCapability` for Action enrichment. Consult the case graph to see which links a commit produced.
