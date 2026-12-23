---
{
  "name": "Narrative Opening",
  "description": "Introduce the protagonist and the circumstances leading to the decision in the case.",
  "phase": "4",
  "extractor_file": "app/services/narrative/opening.py",
  "prompt_method": "generate_narrative_opening",
  "output_schema": {
    "type": "text",
    "description": "One paragraph in the third person"
  },
  "variable_builders": {
    "case_facts": {
      "description": "The facts section of the case",
      "source": "document_sections"
    },
    "primary_maker": {
      "description": "The protagonist identified in the case, if known",
      "source": "NarrativeElements.characters"
    },
    "style_formatting_line": {
      "description": "Shared formatting guidance",
      "source": "app/services/prompt_style.py STYLE_FORMATTING_LINE"
    }
  }
}
---
Write the opening paragraph of a professional ethics case.

## Case Facts
{{ case_facts }}

## Protagonist
{{ primary_maker }}

## Instructions
Use only the facts above. Write in the third person and use the names or designations in the case. Introduce the protagonist, the relevant parties and the circumstances that led to the decision. If the case describes separate situations, keep them distinct.
Stop before the choice or outcome. Omit questions, advice, imagined motives, hypothetical consequences and Board conclusions.
{{ style_formatting_line }}
Return only the paragraph.
