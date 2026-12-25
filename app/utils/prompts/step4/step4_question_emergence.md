---
{
  "name": "Step 4 Question Emergence / Toulmin (Phase 2E)",
  "description": "Analyzes WHY each ethical question emerged using Toulmin's model, grounded in the committed entity subgraph. Questions are Q-numbered; the LLM returns question_index-keyed analyses with exact entity labels resolved to URIs post-parse.",
  "phase": "2E",
  "extractor_file": "app/services/step4_synthesis/rich_analysis.py",
  "prompt_method": "RichAnalyzer.analyze_question_batch",
  "output_schema": {
    "type": "array",
    "items": {
      "question_index": "int, 1-based Q-number within the batch",
      "data_events": "[event label]",
      "data_actions": "[action label]",
      "involves_roles": "[role label]",
      "competing_warrants": "[[obligation A label, obligation B label]]",
      "data_warrant_tension": "string, 1 sentence",
      "competing_claims": "string, 1 sentence",
      "rebuttal_conditions": "string, 1 sentence",
      "emergence_narrative": "string, 1-2 sentences",
      "confidence": "float 0.0-1.0"
    }
  },
  "variable_builders": {
    "toulmin_context": {
      "description": "Concise Toulmin argumentation framing (DATA/WARRANT/REBUTTAL); empty string when the academic-references module is unavailable",
      "source": "app.academic_references.frameworks.toulmin_argumentation.get_concise_emergence_context()"
    },
    "questions_text": {
      "description": "Batch questions numbered Q1..Qn as 'Qn. label: text' lines",
      "source": "code-built in analyze_question_batch from the questions list"
    },
    "entities_text": {
      "description": "Entity subgraph: nodes with definitions plus committed fulfills/violates/guided-by edges in label form (edge targets validated against the extracted labels)",
      "source": "format_subgraph(foundation.to_entity_dict(), _committed_edges_by_label(case_id, entity_dict))"
    },
    "facts_text": {
      "description": "The Facts section of the case, verbatim; '' when unavailable (the block is then omitted). The chronology of the emergence narrative must follow it",
      "source": "caller (analyze_question_batch facts_text) or RichAnalyzer._load_facts_text(case_id)"
    },
    "style_formatting_line": {
      "description": "Shared ProEthica no-em-dash output formatting clause",
      "source": "app.services.prompt_style.STYLE_FORMATTING_LINE"
    }
  }
}
---
Analyze WHY each ethical question emerged using Toulmin's model.

{{ toulmin_context }}
{% if facts_text %}
## CASE FACTS (the chronology of the case; the emergence narrative must follow it)
{{ facts_text }}
{% endif %}
## QUESTIONS TO ANALYZE
{{ questions_text }}

## EXTRACTED ENTITIES
{{ entities_text }}

Identify whose conduct the question concerns and what each participant did. Use
involves_roles for roles in those events. Omit the Board of Ethical Review when it
authored the opinion. Keep a licensing board or other body that acted in the case.
Use actions and events in the case itself as data. Identify earlier decisions as
precedents in the explanation.

Use competing_warrants only when two distinct obligations support different
courses of action on the same question. Explain the choice and who owes each
duty. A risk, a permission or a practical obstacle can explain a question without
creating a second duty. If the duties reinforce each other, describe how they do
so and use an empty list. Use [] for any list with no supported entries. Leave
unsupported claims and rebuttal conditions empty.

For EACH question, use exact entity labels from the list above.{% if facts_text %} State the
triggering facts in the order the CASE FACTS give them; do not place a later event before an
earlier one.{% endif %} Output JSON:
```json
[
  {
    "question_index": 1,
    "data_events": ["event label", ...],
    "data_actions": ["action label", ...],
    "involves_roles": ["role label", ...],
    "competing_warrants": [["obligation A label", "obligation B label"]],
    "data_warrant_tension": "How the facts raise this question, including any competing duties",
    "competing_claims": "What the duties support, if applicable",
    "rebuttal_conditions": "1 sentence on what creates uncertainty",
    "emergence_narrative": "1-2 sentences explaining why this question arose",
    "confidence": 0.8
  }
]
```

Include all questions in this batch.

{{ style_formatting_line }}
