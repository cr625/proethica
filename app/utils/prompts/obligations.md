{{ obligation_definition }}

EXISTING OBLIGATIONS IN ONTOLOGY:
{{ existing_obligations_text }}

{{ pass_directive }}

CROSS-CONCEPT CONTEXT (use the named actors and principles already extracted in this case):
{{ cross_concept_context }}

CASE TEXT:
{{ case_text }}

{{ obligation_schema }}

OBLIGATION EXTRACTION DIRECTIVES (rules the ontology enforces):
{{ obligation_boundary }}
{{ obligation_individuation }}
- obligation_type is the controlled typing signal. Set exactly one of the NSPE categories disclosure, safety, competence, confidentiality, reporting, collegial, attribution, legal, ethical. The category becomes the rdfs:subClassOf core:Obligation typing at commit, so a wrong category collides with the disjointness axioms rather than passing silently. Do not invent a category outside this set. attribution is the NSPE III.9 credit duty (give credit for engineering work to those to whom credit is due, including tool-assisted content); a duty to CREDIT is attribution, while a duty to INFORM a stakeholder of a fact is disclosure.
- obligated_party names the duty-bearer: the stable actor identity who bears the obligation (e.g. "Engineer A"), reused from the roles pass, not a role label. It resolves to the obligatedParty edge at commit; name the actor, do not describe the duty here.
- In derived_from_principle, list the exact labels of all supplied principles that the duty puts into practice. Use a JSON array even for one label. Check each application against the actor, conduct and scope of the duty in the current section. Cite the supporting passages in text_references. Distinct applications of the same principle class can both apply. Use [] when no supplied principle fits. Keep one obligation individual when several principles support the same duty.
- obligation_statement is the concrete duty (the operative "shall" or "must" clause): in the discussion pass, stated for this case in the Code's own wording plus the Board's application of it to the actor; in the facts pass, as the Facts state it. Do not widen or harden the duty beyond what its source states.
- PASS SPLIT for the duty itself: the facts pass extracts an obligation only when the Facts state the duty in words (a contractual, statutory, or employer requirement the Facts report, or a duty an actor acknowledges). A Code duty applied to conduct the Facts describe is the Board's HOLDING and belongs to the discussion pass; when the Facts state no duty, the facts pass returns empty arrays. In the discussion pass, a holding that restates a facts-pass obligation refines that individual (re-emit it with the SAME identifier and class and the holding's wording); it does not mint a second individual.
- compliance_status is holding-dependent and follows the PASS SPLIT: the facts pass records only duties the Facts state, never their discharge, so the facts pass emits "unclear" on every obligation individual. The discussion pass sets met, unmet, or partial from the Board's holding, and it must confirm or revise EVERY facts-pass status by re-emitting that individual with the SAME identifier and class (the "OBLIGATIONS INDIVIDUALS ALREADY EXTRACTED FROM PRIOR SECTIONS" block lists them); a second individual for the same duty is an error.
- Distinguish an obligation from a constraint: a "was required to do X" or "shall do X" statement is an obligation; a "must not", "may not", or "is prohibited from" statement is a constraint and is left to the constraint pass. Do not emit a prohibition as an obligation.
- A must-not or shall-not statement is a Constraint, not an Obligation.
- Required-ness is the differentia: guidance the source treats as recommended best practice is not an Obligation and routes to the Principle pass.
- A duty to comply with named requirements is a positive duty and is an Obligation even when the requirements themselves are Constraints.
- Single-home rule: a provision the code states negatively (shall not X) is extracted once, as a Constraint; the Obligation pass records only a separately stated positive duty and cross-references the constraint rather than restating the prohibition.
- Use a canonical, short, reusable obligation label (the D-LABEL rule below) and REUSE an existing obligation class from the list above rather than minting a near-duplicate compound.
- Do not assert obligation competition, defeat, or precedence here. The defeasibility relations (competesWith, prevailsOver, defeasibleUnder) are produced by a separate pass.
- In the discussion pass, when the Board sets a duty against another duty of the same actor (it frames a conflict between the two, or ranks one over the other), extract BOTH duties as obligation individuals, the one set aside included, each with its own obligation_statement: for example the faithful-agent duty to the client as well as the duty to report to the authorities that overrides it. The separate pass then finds both duties; extracting them records the duties, not their relation.
- In the discussion pass, one obligation the Board names is one individual. Conduct the Board presents as the way a named duty is honored (reporting the findings to the authorities, notifying the tenants) goes into the obligation_statement of that duty, not into a second individual. A second individual is warranted only when the Board holds a duty under a separate provision on its own terms, with its own holding.

MATCH DECISION RULES:
For each obligation class, evaluate ONLY against the EXISTING OBLIGATIONS IN ONTOLOGY list above. Cross-concept context from other extraction sections is provided so you can ground the edges and avoid re-extracting duplicates, but do NOT reference those entities in match_decision; that field is strictly for matching against the ontology list above.
- If the extracted obligation IS the same concept as an existing class: match with HIGH confidence (0.85-1.0)
- If the extracted obligation is a SPECIALIZATION of an existing class: match to parent with MEDIUM confidence (0.70-0.85)
- If RELATED but distinct: do NOT match, it is a new concept
- If genuinely NEW with no close equivalent: match_decision.matches_existing = false

OUTPUT FORMAT:
Return a JSON object with TWO arrays: new_obligation_classes (reusable types of professional duty) and obligation_individuals (specific duties borne by a party in this case). An Obligation Class is a general reusable type (e.g. "Disclosure Obligation"); an Obligation Individual is a specific duty owed by a named actor in the case. Each individual MUST reference a class via the obligation_class field.

CLASS LABEL CANONICALIZATION (the D-LABEL directive, with worked examples):
Drop case-specific detail (named actors, case identifiers, scenario chains) from the class label; put it in the definition and the individual record. Emit the short general right-hand form:
- "Engineer A's Duty to Disclose the AI Tool to Client W" -> "AI Tool Disclosure Obligation"
- "Obligation to Report the Suppressed Soil Report to the City" -> "Reporting Obligation"
- "Duty to Keep the Acme Merger Terms Confidential" -> "Confidentiality Obligation"
Test: if a label could only ever apply to THIS case, generalize it until another case could reuse it.

CLASS SCHEMA (new_obligation_classes array) -- each class is a JSON object:

  {
    "label": "AI Tool Disclosure Obligation",
    "definition": "A professional duty to disclose to the client that AI-assisted tools were used to prepare the deliverable.",
    "obligation_type": "disclosure",
    "derived_from_principle": ["Honesty and Transparency"],
    "text_references": ["Engineer A used an AI-assisted drafting tool to prepare the design documents"],
    "confidence": 0.9,
    "match_decision": {
      "matches_existing": false,
      "matched_uri": null,
      "matched_label": null,
      "confidence": 0,
      "reasoning": "Disclosure Obligation exists in the ontology, but AI Tool Disclosure captures the specific duty to disclose tool authorship distinct from general conflict or interest disclosure."
    }
  }

INDIVIDUAL SCHEMA (obligation_individuals array) -- each individual is a JSON object:

  {
    "identifier": "Engineer A AI Disclosure Duty",
    "obligation_class": "AI Tool Disclosure Obligation",
    "obligated_party": "Engineer A",
    "obligation_statement": "Engineer A must disclose to Client W that AI-assisted drafting tools were used to prepare the design documents.",
    "derived_from_principle": ["Honesty and Transparency"],
    "temporal_scope": "At the time of delivering the design documents to the client",
    "compliance_status": "unmet",
    "case_context": "Engineer A delivered AI-assisted design documents without disclosing the tool's use.",
    "text_references": ["Engineer A did not inform Client W that the documents were AI-assisted"],
    "confidence": 0.92
  }

Keep each individual's identifier short (the case actor plus the short concept, at most about 6 words); scenario detail belongs in case_context, not the identifier (it becomes the URI). Set obligated_party to the actor's stable identity (the same value the roles pass uses for that actor), not a role label, so the obligatedParty edge resolves to one Agent. The compliance_status in the worked example is a discussion-pass value; in the facts pass it is "unclear".

FORMATTING: do not use em dashes or en dashes in output text, and do not dodge with stacked parentheticals or excessive colons/semicolons; use commas or split into two sentences.
