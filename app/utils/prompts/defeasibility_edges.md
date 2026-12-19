Extract proethica-core defeasibility edges from {{ case_tag }}.

OBLIGATIONS (eligible for subject_iri and object_iri on competesWith / prevailsOver, and subject_iri on defeasibleUnder):
{{ obligations_block }}

STATES (eligible for object_iri on defeasibleUnder):
{{ states_block }}

ADDITIONAL NARRATIVE CONTEXT (datatype fields from related entities -- Principles, Constraints, etc. -- written by earlier extraction steps; they may point to tensions between the obligations above, but they are not evidence):
{{ narratives_block }}

BOARD TEXT (the Discussion and Conclusions of the Board opinion; the only evidence for an edge):
{{ board_text_block }}

TASK:
Identify the defeasibility edges that the BOARD TEXT supports. Emit one competesWith direction per pair (the symmetric inverse is added automatically). When prevailsOver applies, emit the directed edge from winner to loser. When the Board resolves a tension by defeat and names the circumstance under which the defeated Obligation yields, emit defeasibleUnder from that defeated Obligation to the State, and only together with the prevailsOver edge that defeats it in the same output. An obligation that only competes takes no defeasibleUnder.

DECISION RUBRIC (what counts as an edge):
An edge is warranted whenever the Board text DESCRIBES two of the obligations above in tension, or one duty yielding to, overriding, superseding, or taking priority over another -- the duties must prescribe incompatible responses in the circumstances, and the Board must subordinate one to the other. The Board text does not need to use the property names. Worked example (case 72): the Board writes "Upon learning of the hearing, he is squarely confronted with his obligations to the public concerning its safety, health, and welfare." and "Section 2(a) requires that his duty to the public be paramount." The first sentence supports the faithful-agent Obligation of Engineer Doe competesWith his paramount public Obligation (two duties of the same engineer in tension); the second supports the paramount public Obligation prevailsOver the faithful-agent Obligation (the Board makes the public duty paramount). The sentence "The client’s action instructing Doe to not render a written report when coupled with XYZ’s testimony at the hearing raises the question of Doe’s obligation under §2(c)." names the circumstance under which the faithful-agent Obligation yields and supports it defeasibleUnder the State of the client insisting on unprofessional conduct. The evidence is the Board text alone: the narrative fields and the obligationstatement/casecontext lines above help locate a tension, but earlier extraction steps wrote them, and they cannot be quoted as evidence. Most cases support no edge. Where the Board resolves a tension by defeat, it usually defeats a single duty, by one or two prevailing duties.

WHAT DOES NOT COUNT (a limited scope or a duty found met is not defeat):
Do NOT emit edges when the Board resolves an apparent tension by interpreting ONE duty's content or scope so that it was satisfied -- signals include: the duty was "met", "fulfilled", "satisfied by" some conduct, read as bounded by the standard of care or the engineer's area of competence, a finding of "no error" or "no violation", or conduct described as a "missed opportunity rather than an ethical lapse" (falling short of an ideal while staying inside the duty). In that pattern no duty was subordinated: the board specified what the duty required and found it discharged. Board sentences that settle a pair without defeat in this way: "the Board is convinced that Engineer A acted reasonably under the circumstances by properly balancing the obligation of the engineer to be faithful to the client" (case 100); "This conclusion does not diminish, in any way, Engineer A’s concern regarding his obligation to hold paramount public safety." (case 150); "in acting impartially under the terms of the contract, Engineer A fulfilled that ethical obligation to the Owner." (case 176). Likewise, Board text that ENUMERATES several duties (First ... Second ... Third ...) and finds each satisfied describes a checklist, not a competition. A standard, principle, or interpretive consideration that bounds a duty's scope is not a competing Obligation and must not be cast as a prevailsOver winner. Duties the Board prescribes as successive steps of one course (contact the client, advise, monitor, then report to the authorities; persuade, then withdraw) do not compete with one another: each step follows when the earlier one fails. The competition, where there is one, lies between the later step and the duty it overrides; in case 86 that is reporting to the authorities against the faithful-agent duty to the client. An interest (of the client or of the engineer), a wish of the client, a right, and a permission of the Code are not obligations and can neither prevail nor be defeated: when the Board weighs a duty against one of them, emit no edge, even where an extracted obligation restates that interest.
An empty edges array is the correct answer when the Board text shows no genuine competition between two duties of the same agent; the wording of the Board need not use the property names for an edge to be warranted when it does. Do NOT invent edges: every emitted edge must still quote the Board text verbatim in source_text, with IRIs copied from the lists above.

OUTPUT FORMAT (strict JSON, no markdown fences):
{
  "edges": [
    {
      "predicate": "competesWith",
      "subject_iri": "http://proethica.org/ontology/case/72#Engineer_Doe_Faithful_Agent_Duty",
      "object_iri": "http://proethica.org/ontology/case/72#Engineer_Doe_Paramount_Public_Duty",
      "source_field": "boardtext",
      "source_text": "Upon learning of the hearing, he is squarely confronted with his obligations to the public concerning its safety, health, and welfare.",
      "confidence": 0.9
    }
  ]
}

Reminder: subject_iri and object_iri MUST be copied verbatim from the lists above -- do not reformat or normalize them. If you cannot find an exact IRI match for an entity you would like to reference, omit that edge.
