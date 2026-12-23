# Changes

ProEthica is a research prototype, and the case data are revised as the extraction improves. This page lists the revisions that change what the case pages show, newest first. Figures and examples in publications show the data at the time of writing; each **Obligation Conflicts** page gives the date of the case data it shows.

## 2026-12-23

**Decisions and Board conclusions.** We checked the links between decisions and Board conclusions across all 120 cases. In [the air pollution permit case](/scenario_pipeline/case/175/step4/review#decision-points), the Board found that Engineer A acted ethically in refusing to issue the permit. It also found that issuing the permit or withdrawing from the project would have been unethical. The decision about refusal now links to the Board’s third answer. Readers can see the findings on issuance and refusal together.

**Case graphs.** When a decision concerns a professional role, the graph now links the decision to that role. When a decision involves both a professional duty and a constraint, readers can follow both links from the decision.

## 2026-12-22

**Case facts and timelines.** We checked the facts, participants and sequence of events in all 120 cases against the original opinions. In [Case 97-2](/scenario_pipeline/case/178/step4/review#timeline), Engineer A waited a year before seeking work from clients of the former employer. The Board considered that choice in finding A's conduct ethical. It set no minimum waiting period.

In [Case 25-1](/scenario_pipeline/case/184/step4/review#timeline), Engineer Z promised to finish the current assignment and requested a transfer after delivering the documents. The timeline ends with the request. The Board discussed how Firm A might respond.

**Explanations and graphs.** Select an action on the timeline to read the explanation and see the duties associated with it. The graph uses the same action title for the explanation.

## 2026-12-21

**Case facts and timelines.** We reviewed 30 more cases, bringing the total to 90 of 120. In [Case 00-5](/scenario_pipeline/case/137/step4/review#timeline), the County Commission declined to reopen the bridge. The timeline now distinguishes that decision from the later decision to reopen the bridge with a five-ton limit. The opinion does not say who made the later decision.

**Case facts and timelines.** We reviewed the facts, participants and sequence of events in 60 cases. In [Case 16-3](/scenario_pipeline/case/99/step4/review#timeline), Firm B missed the city’s deadline. The Board advised Engineer A to return the envelope unopened. The opinion leaves A’s response open. In [Case 63-5](/scenario_pipeline/case/103/step4/review#narrative), the city engineer could receive a design commission from the same city he advised.

**Links to OntServe.** In [Q&C](/scenario_pipeline/case/184/step4/review#questions), select **Determinative facts** or **Determinative principles** under ProEthica’s analysis to follow the links to the case ontology. The Board’s text appears above the analysis.

**Decisions.** We checked all 558 decisions in 120 cases against the Board’s opinions. A decision card marks a Board choice only when the Board selected one of the alternatives. In [Case 25-1](/scenario_pipeline/case/184/step4/review#decision-points), the Board permitted Engineer Z to participate to protect personnel or to decline on grounds of conscience. Both alternatives appear on the first card.

**Questions and conclusions.** We checked ProEthica’s analysis of each of the 184 Board conclusions. [Q&C](/scenario_pipeline/case/8/step4/review#questions) shows the Board’s questions and conclusions with ProEthica’s analysis beneath each conclusion. Signed-in readers can select **Show Generated Q&A** to include the additional questions and answers in **Q&C**, **Flow** and **Entities**.

## 2026-12-20

**Board questions and conclusions.** Each case pairs the Board’s questions with its conclusions and identifies ProEthica’s analysis separately. In Case 04-11, each of the four findings appears with the facts of that situation. In Case 75-5, two examples of personal misconduct share one conclusion.

**Decisions.** The decision cards and narratives now reflect corrections to the options attributed to the Board in 50 cases. The flow graph distinguishes findings that reach different outcomes within a single answer.

**Class definitions.** The definition of a class of the extended ontology states what the class covers and no longer describes the case in which the class was first identified. Of the 583 definitions, 471 were restated, most of them because they described that case or were narrower than the name of the class and the individuals of other cases that it types. A class shows its definition alone, without the wording that single cases gave it. [Ontology Integration](admin-guide/ontology-integration.md#ontology-layers)

**Constraints and obligations.** The case data often record one requirement of an agent in two forms: as an obligation, and as a constraint that prohibits the contrary conduct. `prohibitionFormOf` links such a constraint to the obligation of the same agent. `boundsObligation` links a constraint to an obligation of the same agent whose scope, time, trigger or manner it states. The core ontology (`proethica-core` 2.11.0) defines both relations, and 97 cases record 241 such links. [Ontology Properties](concepts/ontology-properties.md#normative-relations)

## 2026-12-19

**Resolved without defeat.** This section of an **Obligation Conflicts** page shows a resolution in which the Board limits the scope of one obligation so that another obligation of the same agent applies. Each card names both obligations and quotes the sentence of the opinion on which the resolution rests. A case shows the page only when it records such a resolution or a conflict between obligations. [Defeasibility View](viewing/defeasibility.md)

**Comparison across cases.** **How comparable cases resolved this and related tensions** lists the resolutions without defeat alongside the conflicts and shows how the Board resolved each pair of duty types: one duty prevailed, or the scope of one was limited. The closest instance-level matches come only from cases that share at least one duty type with the conflict.

**Timelines.** The timeline of a case shows the actions and events that occurred in the case. Those that the opinion prescribes, anticipates, mentions as background or cites from earlier cases remain in the case data but are not placed on the timeline.

**New cases.** Each relation between obligations extracted for a new case cites the Discussion or Conclusions of the Board, and each extracted action or event records whether it occurred in the case. An obligation or constraint whose proposed class the verification gate excludes is judged on its own statement and kept when the opinion supports it. [Verification Gate](admin-guide/architecture.md#verification-gate)

## 2026-12-18

**Obligation conflicts.** `competesWith` relates two obligations of the same agent that the Board treats as calling for incompatible responses. `prevailsOver` marks the obligation that the Board holds to govern, and `defeasibleUnder` the circumstance under which the other obligation gives way. Only conflicts that meet this definition are recorded, so fewer cases show them. The core ontology (`proethica-core` 2.10.25) defines the relations in these terms. [Ontology Properties](concepts/ontology-properties.md)
