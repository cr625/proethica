# Reviewing the evidence behind ethical arguments

A reader who follows a link should find support for the claim, its reasoning or a stated limit. Review one opinion at a time. Apply the same test to each relationship. The opinion determines which relationships exist.

## Before each batch

Refresh the case register and read the open follow-ups, the component notes for the proposed cases and any changes since the last run. Do this when resuming work and when moving straight from one batch to the next. Check whether an earlier finding still applies to the current records.

* Fix a shared issue first if it could change the evidence, invalidate the checks or force repeated edits. Identify every affected case, including those already reviewed. Recheck those cases after a shared change.
* Keep questions about a particular actor, duty or event with that opinion. Flag any record that a rebuild could lose before changing it.
* Compare the class identifier in each working record with the type actually assigned in OntServe. Check the class record and the individual’s saved types even when the match field is empty. In Case 133 the two systems agreed on the label for the limit on further reporting. One still classified it as whistleblowing.
* Leave unrelated work in the queue with a reason and a point for revisiting it.

Record the priorities once in the batch notes and update the tracker. If nothing needs fixing first, say so and continue. Revisit the priorities if a new finding affects other cases.

## Start with the opinion

Read the original facts, questions, discussion, conclusions, dissent and subsequent action before opening the stored analysis. Identify the speaker, the actor, the conduct, who was affected, what was known at the time and the degree of obligation. Separate reported conduct from allegations, assumptions, recommendations and examples from other cases. Record a first reading.

Use the nine components in both directions. From each action, event or state, trace the affected parties, roles and possible obligations. From each obligation, principle or constraint, identify the responsible party, conditions, capabilities, resources and expected response. Look in the text for omissions and passages the graph missed. Preserve empty categories when the evidence ends.

## Apply the same questions to each relationship

| Relationship | Evidence to look for | What to check |
| --- | --- | --- |
| Actor and role | Who acted and in what capacity at that time? | Distinguish the firm, its principals, its client and the reviewing body. Check each participant in joint conduct. |
| Action and obligation | What did the actor do, and what did that actor owe? | Trace all duties linked to the action. A duty may be shared, separate for each actor or specific to just one participant. Explain any difference. |
| State and obligation | Which fact makes the duty apply? | Distinguish a trigger from a motive, the occasion for acting or a later finding. Check exceptions and timing. |
| Obligation and principle | Why does this standard apply to this actor? | A principle invoked by an objector may explain the objection. Check separately what grounds the other party's duty. |
| Claim and evidence | Which passage supports this use of the linked entity? | Distinguish facts, reasons, backing and qualifications. Identify the speaker. Explain any inference made by ProEthica. |
| Decision and condition | Which risk or limit did the Board consider in evaluating this choice? | Identify the passage and preserve any qualification. A possible consequence can explain a decision even if the event never occurred. |
| Decision and argument | Does the argument address the decision as described? | Check all applicable decisions and both directions of navigation. Preserve the version the reader selected. |

For each material assertion, retain the case, subject, relationship, object, supporting passage and speaker. Record any condition and whether the link is explicit, inferred or unresolved. Two supported entities can still have an unsupported relationship. A link inferred from the Board's conclusion cannot independently justify that conclusion.

## Check secondary definitions

Compare the primary definition with the opinion. For each additional definition, check its source URI against the current OntServe class. If a passage also appears in another case, identify which facts, participants and Code provisions belong to each opinion. A shared principle can apply in both cases while an example belongs in only one. In Case 146 the Board invoked III.1.f when discussing possible bias. In Case 184 the same provision concerns how engineers should treat a colleague who objects to future assignments.

Read the card as it appears in the entity review. Follow both the heading and the matched class link. Compare them with the case individual and its assigned type. Preserve a supported primary definition when removing an unrelated example. Check the saved responses, the rendered card and the graph after editing. Record the comparison in `secondary-definitions.json`. In case 5 the firm had to follow the Code. Its licensed supervisors bore responsibility for ethical practice. Those duties have separate class links. Compare the card with the specific individual before changing a heading. Check both the Facts and Discussion views, since each can supply a different definition.

## Test the classification against the opinion

Read the definition of each class assigned to a linked individual. State what it implies about this actor, action, condition or duty. Find the passage that supports that inference. Check the class shown in OntServe and the one recorded in ProEthica. Include principles and duties reached through the first link. A class left over from the original extraction can survive changes to the individual’s description.

Check the shared vocabulary first. If only the case ontology defines a class, verify its label, parent and definition there. In Case 129, B’s subcommittee membership describes a function on the committee. It establishes no additional occupation.

In Case 143 the county engineer ordinarily submitted plans with a recommendation. The class Reporting Obligation concerns violations or unsafe conditions. Duty Performance Obligation explains why reviewing plans belonged to the office. Former Section 8(b) explains why Doe could not perform that function on his own submission.

Compare each pair of related concepts. In Case 117 fairness explains why the city should give eligible firms an opportunity to compete. The Board’s assumption about procurement procedures limits the conclusion. Each link should tell the reader which idea it supports. When the opinion supports only a broader class, use that class and retain the specific facts in the case description. Check what other cases use before changing any shared definition.

## Checklist for changes to the role hierarchy

Use one record for each proposed change to a shared class and a short entry for each affected case. Give each check a status of Pending, Verified, Open or Inapplicable and a reference to the evidence. For an open item, identify the next action. For an inapplicable item, give the reason. Keep this record with the review files. Readers should see the case and its evidence.

Start a record with these fields. Use one row per affected assertion and keep the full comparison in a separate file.

| Class and proposed change | Case and individual | Opinion passage and speaker | Consequence for the graph and reader | Status and evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| Inspector Engineer under Regulatory Authority | 111, Engineer A | Facts, paragraph 1. The insurer hired A’s firm. | The parent implies statutory oversight. The facts establish a private inspection. | Open. Compare both asserted parents with the authority described in the opinion. | Check the other inspection roles before changing the class. |

### Before editing a shared class

- [ ] **State the inference.** Write the class URI, current parents and proposed parents. Express the consequence in a sentence about a person or organization. Could someone hold this role without having the authority, qualifications or duties of each parent? One counterexample calls the shared inference into question.
- [ ] **Verify the versions.** Compare the active OntServe ontology, the shared vocabulary files, the entity index and the class page. Inspect every asserted parent and its ancestors. A single indexed parent can hide a second path. Record which ontologies the validator loads and compare the declarations in each case.
- [ ] **Find affected cases.** Search the collection for the class and all its descendants. Include individuals with several types, earlier class names, local declarations and cases that passed validation. Record the case, individual, bearer, evidence, incoming and outgoing relationships, linked arguments and other views that use the record.
- [ ] **Read each opinion first.** For each party, record the source passage, speaker, time and capacity. Distinguish occupation, institution, client relationship, public responsibility and participation in a proceeding. Check whether the text establishes authority to act, a duty to act, actual conduct or only a possibility.
- [ ] **Choose where to correct the error.** A mistaken assignment belongs in the case. An implication that fails for legitimate members of the class warrants a shared correction. A warning about an accurate classification may instead call for a change to the SHACL shape. Explain what would happen to other cases under each proposed correction.

For example, Case 111 identifies a licensed engineer inspecting homes for an insurer. Which passage would authorize that engineer to regulate someone else’s work? Test the same parent against inspectors who work for a public body. Check each person’s authority separately.

### Before and after a change

- [ ] **Save the baseline.** Record the opinion, Board text, reader, shared vocabulary, case graph and database versions. Save a restore point, the current warnings, the graph nodes and edges, and the public views. Keep a separate record of the proposed changes.
- [ ] **Test the inference in isolation.** Compare asserted and inferred types and the duties and relationships that follow. Check for another path to a removed parent, lost legitimate roles, conflicting types, missing references and newly implied duties. Run Pellet and SHACL without automatic repair. Explain each change in the results.
- [ ] **Trace each decision.** Follow the party through the actions, events and states to the relevant obligations, principles, constraints, capabilities and resources. Check the claim, grounds, warrant, backing and any limits against the opinion. Keep all supported arguments. State what the inference contributes to the explanation.
- [ ] **Reconcile the records.** Compare ProEthica’s working records, saved decision and narrative responses, OntServe’s current case graph, index, evidence and shared class definitions. Check labels, definitions, notes and passages. Follow every changed relationship in both directions. Compare the decision maker in the opinion with the agent URI in both saved responses, the canonical decision, the OntServe relationship and both graph views. Check each party to a joint decision. A matching label alone cannot establish identity. Rehearse the write and rollback before applying it in development.

### What readers see

| View | Evidence to check |
| --- | --- |
| Entities | Compare both graph views by node and by relationship. Check the party, role, description, direction and destination of every changed edge. |
| Flow and Q&C | Compare Board questions, answers, attribution, links and counts with the baseline and the opinion. Check for retired questions. |
| Provisions and Precedents | Verify which rule applied to which party at that time. Separate the facts and rules of earlier opinions. |
| Timeline | Distinguish events that occurred from hypothetical outcomes and prescribed acts. Check the actor, order and any compliance finding. |
| Narrative and Ethical Arguments | Follow every decision to its arguments and back on desktop and phone. Inspect the linked individuals, their supporting passages and the reasoning. Test the anonymous reader, print view and earlier bookmarks. |
| OntServe | Open the individual and each relevant class. Compare the hierarchy, evidence, related individuals, backlinks and downloadable graph. Check scope and editor notes for useful distinctions. |

### Closing the review

- [ ] **Read the explanation again.** Would a reader following the links infer anything stronger than the opinion supports? Check for a missing party, an assumption presented as fact, a duplicated finding, or a rule presented as a Board decision. Reopen any affected case whose explanation has changed.
- [ ] **Record the result.** Save the differences and verification results separately from the short case record. Record residual warnings and their disposition. A batch can pass its case checks while a shared class remains under review. Keep those statuses separate. Record the local development commit, verified backup and next case.

## Follow the reader's path

1. Open each decision, its arguments and all return links in the anonymous reader. Check the people and organizations, primary and additional ontology links, older bookmarks and any displayed open issues. Confirm that the link label, destination and case agree.
2. Read the individual, class definition, source evidence and relevant notes in OntServe. Follow outgoing relationships and incoming references through the supporting records, including earlier decisions and any linked questions, conclusions and provenance. Check the same assertion in ProEthica's saved response, graph and other visible views. Compare the committed OntServe record with the working record where they differ. Record a discrepancy once and refer back to it.
3. Check each branch until its supporting passage, an explicit limit or a contradiction is identified. Reuse an inspected record within the case, checking its relevance to each new claim. Cover separate claims, even when they share a destination. Check references to a precedent against the speaker's use of it. Confirm that shared review activities return the reader to the right case.
4. Expand every provision in the Provisions tab. Read each explanation against the opinion, including links outside the initial selection. Identify whose conduct the provision concerns, when the duty arose and whether the Board required, permitted or encouraged the response. Verify the saved links, the OntServe relationships and both graph views. In Case 17 the fill predated regulation. Section II.1.f concerned R’s duty to report H’s unlicensed practice. The Board left further referral about water quality to R’s judgment.
5. When several parties face the same choice, establish whether they acted together or separately. Follow each party’s links from the decision to the duties and the capabilities those duties require. In Case 161 each firm made its own proposal. Each needed to assess its own qualifications.
6. For every Board conclusion, compare the facts and principles in ProEthica’s saved analysis with the OntServe evidence file. Follow each link in both directions and check the quotation at each fact. Compare the result with the original opinion. A page can load and silently omit a reference.
7. Inspect the derivation for that particular explanation in the graph and the OntServe database. Its `prov:wasDerivedFrom` links should identify the explanation, the opinion and each fact and principle cited in the reader. Check the passages recorded in `prov:value`. Other sources may support a condition or duty. Read them before deciding whether they belong. In Case 118 the first answer addresses the safety of A’s fee proposal. The second addresses B and C’s grounds for protesting.
8. Turn the type hubs off and trace the case relationships again. A line to a category tells the reader how an entity was classified. Check separately who holds the role and to whom the duty is owed. In Case 8, Engineer L owes a duty to the community that depends on the watershed. The graph identifies the community as an instance of Public Interest, a subclass of Agent. Check the direction of the duty and the link to the community’s role with the hubs both on and off.
9. When correcting the text of a case, compare the rendered Facts with the original opinion and the saved sections. Some pages display a separate HTML copy. Preserve the source snapshot and verify the annotations after correcting the display.
10. After renaming or merging an entity, compare the timeline and both graphs with the earlier views. Check which action first changed each state. In Case 60, the signature triggered the licensing violation. The Board’s explanation of its effect adds no second occurrence.
11. Compare withdrawn temporal relations with the current records by case, row and both endpoints before and after each batch. A change to an endpoint label can make a withdrawn relation visible again. If one reappears, check the opinion, the saved responses and the committed graph before removing the obsolete record. Verify that the supported events and relationships remain visible. Keep internal review activities out of the reader.
12. Compare each duty in OntServe with both graph views by case URI and responsible party. A duty can have no extraction row. Trace any exception back to its source. Check whether the opinion records an action, recommends it or merely raises the possibility. A suggestion that an engineer contact officials does not establish that the engineer exercised a skill.
13. Build the graph from the proposed records before applying a batch. Trace each supporting link with the type hubs off. For a joint decision, check the link to each party’s duty. In Case 113, Engineers A and B assessed the same design. Each owed a duty to the public. Compare both graph views with the proposed relationships after applying the edits.
14. Compare the destinations of the argument links with both graphs. Exclude category links when counting relationships. Check for missing nodes as well as isolated ones. Match by case URI. For an action or event without a URI, require a unique match by case, type and preferred or original label. Read the supporting passage before adding a relationship. In Case 108, the Board considered the cost of insurance. It identified no event that made coverage unaffordable. See `argument-conditions.json` for the three reviewed cases.
15. For opinions that quote an earlier Code, compare the sections on the case page and in Provisions with the text the Board used. In Case 113, five copies of a heading obscured the three sections the Board cited. Check the number, text and destination of each reference. If the discussion and the reference list use the same number for different rules, preserve the quoted text and explain the difference alongside it. Verify the link for each application. In Case 126 the discussion uses III.8.a for notice and the reference list gives the registration rule.
16. Reread the argument without the labels. What is the strongest contrary passage? What changes if a premise is removed? Does the text still justify the result? Preserve disagreement, uncertainty and the distinction between permission and duty. Reserve an open issue for a question the opinion actually raises and leaves unresolved.

## Decide whether the case is ready

Keep a supported argument when a link fails. Correct the record that introduced the error, or remove an unsupported link while preserving the evidence for the claim. If an entity is missing, record the gap. Never substitute a nearby concept to fill a slot. Recheck dependent views and the return path after a correction.

**Leave the case open while any reader path gives a misleading account of the opinion.** A successful request, a valid graph or a previously reviewed card cannot settle that question. Record the affected claim, path, source passage and disposition. Before closing a case, confirm the revised text, links, graph, attribution and case context in the reader. Recheck affected cases after a change to a shared class or link resolver.

## Use in later extractions

Extract the actor list, conduct, conditions, speaker and evidence before selecting relationship targets. Resolve the named parties against the case roster. Ask separately which parties bear each duty. Preserve the distinction between one shared duty and several duties with different scopes. If the extraction format accepts one actor per record, retain each supported actor and check the complete set after linking.

Run the same checks on candidate links before committing them and again on the rendered result. Flag missing parties, inconsistent references and unsupported inferences for source review. A difference in participant lists is a question for the reviewer. Automatically copying a duty to all participants could create another error.

In Case 76, A and B jointly recommended a delay. Separate public safety duties account for both engineers. In Case 118, B and C jointly protested. The earlier extraction named B alone on the duty. Both firms now appear on the decision and the conditional reporting duty under former Section 12. The Board held that the protest was permissible. It did not require a hearing.

## Reconcile an earlier decision with the opinion

If the Board uses an assumption to justify a conclusion, include it in the analysis of that conclusion. In Case 118, the assumed motive qualifies the protest. The Board never asked the agency to conduct another price review. Preserve the limits the Board actually identified beside the relevant claims and quote the passages.

Correct the active decision and narrative records, including the timeline, and the corresponding case graph and entity index. Compare the evidence file for the Board answers with both the displayed facts and the principles on the resolution pages. Verify the decision makers against the parties in the graph. Check both graph views, fact anchors and class destinations for stale material. Keep prior versions and administrative review notes outside the case reader.

## Check the role against the passage

For each role, identify the party, the work or relationship, and the passage that establishes it. Distinguish what the party did from what the Board suggested. In Case 6 the Board suggests consulting the city attorney. In Case 112 the city attorney actually addressed the council. In Case 177 the developers pay for a municipal review and separately retain the firm for private services. The firm owes distinct duties to the two clients.

Check a job title, a professional qualification and a work assignment separately. Cases 92 and 149 identify technicians. Case 120 describes people preparing documents with CADD under Engineer B’s direction. The work supports the technical role. The opinion leaves the workers’ titles and employment open.

Compare the working class URI, the individual’s type and the current OntServe class and definition. A SHACL warning about a broad participant calls for a source check. Keep that classification when a narrower one would add a fact, as with the mixed group of witnesses in Case 94. Record why and cite the passage in the review log. Revisit the finding when the source, role or shared definition changes.

After a validation run, compare the full set of findings with the reviewed cases. Supply the fresh output of `scripts/review_argument_links.py` and a directory with one validation report per case. Each report records the case file hash in `after.sha` and the SHACL findings in `after.violations`.

```sh
python scripts/review_role_warnings.py --inventory inventory.json --validation validation
```

The comparison leaves all SHACL results intact. A finding counts as reviewed only when the case, message, opinion, role, bearer links, role hierarchy and engineering shapes agree with the review. Read the original passage again for a new or changed finding. If a finding disappears, check that a correction accounts for its absence before closing it. Record the decision and evidence in `data/reviews/role-warnings.json`. Run the source review before changing that file.

When following a decision to an argument, check whether the decision describes the choice that the argument analyzes. Follow each link back to the decision. Compare the text on each entity link with the current definition. A name derived from an older identifier can misstate the conditions even when the link resolves. In case 7 the duty to cite technical work and a contractual duty to disclose AI use require different descriptions.

## Record the review

From the ProEthica root, run `python scripts/review_argument_links.py 118` for one case. Supply several case numbers for a batch or omit them for the collection. Use `--ontology-dir` to select a different directory of case ontologies. The command reads the saved reader records and case graphs. It inventories paths, checks for missing entity targets and groups explicit fulfillment and violation links by joint action. A null value for `outside_linked_duties` means the action has neither kind of link. An empty list means the combined links account for all performers. Neither result establishes that the duties are correct.

The command reads each case’s evidence file from `data/proethica-case-evidence` in OntServe. For staged files, pass `--evidence-dir DIRECTORY` alongside `--ontology-dir DIRECTORY`. Inspect `board_evidence.issues` for a missing answer, stale text, broken reference or missing derivation. The `evidence` fingerprint records which file you checked. If a reference is missing, verify the source and the intended relationship before editing. The command makes no repairs.

Inspect `class_evidence` for each linked entity’s types, definitions and parents. The `classes` fingerprint covers the shared entries for the types used by those links.

Inspect `class_evidence.role_hierarchy` for the named parents of every role in the case. The `roles` fingerprint covers those paths and the shared labels, definitions, comments, scope notes and editor’s notes along them. The register reopens the case when any of these changes. Compare the two versions and read the affected passages before updating the record. In Case 111, tracing the parent of Inspector Engineer Role exposed a claim of regulatory authority that the opinion never made.

Compare the shared files with the current OntServe pages. OntServe uses the named role ancestors from the extended ontology when the file is available. Check that the file matches the current version in the database before interpreting the results. Compare validation on the same case with and without those paths. A warning can disappear because the validator found a parent that the opinion contradicts.

Store one short review per case outside the reader data. Use the case number as the JSON filename. Copy `case` and `versions` from the inventory. Record a passage and finding under `evidence` for each argument key. Summarize the relationship review in `relationships`, the navigation and display checks in `reader` and the final assessment in `judgment`. In `class_review`, explain which distinctions matter to the argument and cite the evidence already recorded. Resolve ambiguous labels and identical descriptions. If the same text genuinely serves two purposes, explain the distinction in `distinctions`. For a flagged action, explain the party difference in `actor_review` under its action identifier. List outstanding corrections in `open`. Set `verified` to true only after reading the evidence and checking the corrected destinations.

Run the command with `--records DIRECTORY --require-verified` before closing a case or batch. It returns a failure for unresolved work, missing evidence, missing destinations, undefined classes or changes to the reader, evidence file, case graph or linked class definitions since review. It checks the record of the review. The reviewer must still compare the actual opinion with the displayed pages, including shared definitions and routing that can change independently of the case files.
