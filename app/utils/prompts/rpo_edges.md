Analyze case {{ case_id }}.

ORIGINAL OPINION
{{ case_text_block }}

ROLES
{{ roles_block }}

PRINCIPLES
{{ principles_block }}

OBLIGATIONS
{{ obligations_block }}

{{ transformations_block }}
For each role, identify the obligations it bears (hasObligation) and the principles that apply to conduct in that role (adheresToPrinciple). Applicability does not imply compliance. For each obligation, identify every principle it puts into practice (derivedFromPrinciple). Check the specific application of each principle against the opinion even when its IRI appears among the candidates. A direct Code requirement can stand on its own when no supplied principle applies.

Return {"edges": [{"predicate": "...", "subject_iri": "...", "object_iri": "...", "source_text": "...", "confidence": 0.9}]} or {"edges": []} when the opinion supports no relationships.
