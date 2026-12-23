"""Prepare the opening paragraph of the case narrative from the case facts."""

import logging
from dataclasses import dataclass, field

from app.services.llm.factory import complete_text
from app.services.prompt_style import STYLE_FORMATTING_LINE
from app.services.step4_synthesis.template_loader import get_step4_template
from app.utils.llm_utils import get_llm_client
from model_config import ModelConfig

logger = logging.getLogger(__name__)


@dataclass
class NarrativeOpening:
    opening_context: str = ''
    protagonist_uri: str = ''
    protagonist_label: str = ''
    llm_traces: list = field(default_factory=list)

    def to_dict(self):
        return {
            'opening_context': self.opening_context,
            'protagonist_uri': self.protagonist_uri,
            'protagonist_label': self.protagonist_label,
        }

    def summary(self):
        return {'has_opening': bool(self.opening_context)}


def _load_case_facts(case_id):
    from sqlalchemy import text
    from app.models import db

    row = db.session.execute(
        text("SELECT content FROM document_sections "
             "WHERE document_id = :cid AND section_type = 'facts'"),
        {'cid': case_id},
    ).first()
    return row[0] if row and row[0] else ''


def generate_narrative_opening(case_id, narrative_elements, *, use_llm=True):
    """Introduce the identified protagonist without inferring a choice or outcome."""
    protagonist = next((c for c in narrative_elements.characters if c.role_type == 'protagonist'), None)
    setting = narrative_elements.setting
    opening = NarrativeOpening(
        opening_context=(setting.description or '') if setting else '',
        protagonist_uri=protagonist.uri if protagonist else '',
        protagonist_label=protagonist.label if protagonist else '',
    )
    if not use_llm:
        return opening

    facts = _load_case_facts(case_id)
    if not facts.strip():
        return opening
    prompt = get_step4_template('step4_narrative_opening').render(
        case_facts=facts,
        primary_maker=opening.protagonist_label,
        style_formatting_line=STYLE_FORMATTING_LINE,
    )
    try:
        response = complete_text(get_llm_client(), prompt, max_tokens=400, temperature=0.3)
        paragraph = response.strip().strip('"').replace('—', ', ')
        if paragraph:
            opening.opening_context = paragraph
        opening.llm_traces.append({
            'stage': 'NARRATIVE_OPENING',
            'description': 'Introduce the case from the facts',
            'prompt': prompt,
            'response': response,
            'model': ModelConfig.get_claude_model("default"),
        })
    except Exception:
        logger.warning("Could not prepare the opening for case %s", case_id, exc_info=True)
    return opening
