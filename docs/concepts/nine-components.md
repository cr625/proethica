# Nine-Component Framework

ProEthica represents an ethics case as **D = (R, P, O, S, Rs, A, E, Ca, Cs)**. Each position holds the instances of one component type and is empty when the opinion identifies none. The core ontology declares the nine types mutually disjoint. [Framework definition and sources](../references.md#nine-component) · [Core ontology](https://ontserve.ontorealm.net/ontology/proethica-core)

In Case 24-1, Engineer L assesses a runoff risk after work resumes and tells Client X. The ability to assess the risk is a Capability, the duty to disclose it at that stage is an Obligation and the notification is an Action. [Read Case 24-1](/cases/8) · [Inspect the case analysis](/scenario_pipeline/case/8/step4/review)

<span id="contextual-grounding"></span>

## Contextual Framework

### Roles (R)

A Role is the position or standing a person or organization holds in a case. It helps determine which duties apply. Engineer L's role as design engineer carries duties to the client and the public. Client X participates as the client that commissioned the design.

### States (S)

A State is a condition of a participant, project or affected system that bears on the ethical assessment. It can persist or hold at a single point in time. The runoff risk to the drinking water source and Client X's budget limit are both States. [Berreby and colleagues on fluents](../references.md#s-states)

### Resources (Rs)

A Resource is a source of professional knowledge, such as a code, standard or prior opinion. In Case 24-1, the Board cites Case 04-8 as an example of a known violation that required disclosure. [Board discussion, p. 5](https://www.nspe.org/sites/default/files/24-1-Balancing%20Client%20Directives%20and%20Public%20Welfare.pdf#page=5)

<span id="normative-structure"></span>

## Normative Requirements

### Principles (P)

A Principle expresses a professional value or standard that guides conduct. In the case analysis, Engineer L's duty to safeguard the watershed derives from the principle of protecting public welfare.

### Obligations (O)

An Obligation specifies what someone in a particular role must do or refrain from doing. The Board found that Engineer L could suspend work without disclosing the initial, unquantified concern. After further study, Engineer L fulfilled the disclosure duty by notifying Client X.

### Capabilities (Ca)

A Capability is a competence a professional agent can exercise. Engineer L's disclosure duty requires the ability to assess runoff risk. The engineer exercised that competence by conducting the additional studies.

### Constraints (Cs)

A Constraint sets a boundary on permissible professional conduct. The Board concluded that it would be unethical for Engineer L to continue the project while Client X refused the protective measures. [Board conclusions 1 and 2, p. 6](https://www.nspe.org/sites/default/files/24-1-Balancing%20Client%20Directives%20and%20Public%20Welfare.pdf#page=6)

## Temporal Dynamics

### Actions (A)

An Action is a deliberate intervention by an agent and can include a deliberate omission. ProEthica records Engineer L's studies and the subsequent notification as two Actions, **Risk Study Conduct** and **Risk Notification**. [Trace the notification from the opinion to the ontology](ontology-guided-extraction.md#trace-risk-notification-in-case-24-1)

### Events (E)

An Event is an occurrence that can change the conditions of a case without itself being a deliberate act. The historic heavy rainfall increased stormwater accumulation at the site. The case analysis links that Event to the State describing the runoff risk to the drinking water source.
