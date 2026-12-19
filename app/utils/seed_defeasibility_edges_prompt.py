"""Seeder for the defeasibility-edge prompt, the shared LLM prompt that emits competesWith,
prevailsOver and defeasibleUnder between the extracted Obligation and State individuals of a case.

The prompt text lives in prompts/defeasibility_edges.md (user prompt) and
prompts/defeasibility_edges_system.md (system prompt); the metadata (name, description, documented
variables, output schema) in prompts/defeasibility_edges_meta.json. The property axioms are not part
of the text: they are rendered from proethica-core.ttl into {{ property_axioms_block }} when the
prompt is built. An update raises the version of the active row and keeps its previous user prompt in
extraction_prompt_template_versions.

Run: python -m app.utils.seed_defeasibility_edges_prompt [--replace] [--note "what changed"]
"""
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from app import db
from app.models.extraction_prompt_template import (
    ExtractionPromptTemplate, ExtractionPromptTemplateVersion,
)

logger = logging.getLogger(__name__)
_DIR = Path(__file__).parent / "prompts"
_SEEDER = "seed_defeasibility_edges_prompt"


def prompt_files():
    """(meta, user prompt, system prompt) as stored in the prompt files."""
    meta = json.loads((_DIR / "defeasibility_edges_meta.json").read_text())
    template_text = (_DIR / "defeasibility_edges.md").read_text().rstrip("\n")
    system_prompt = (_DIR / "defeasibility_edges_system.md").read_text().rstrip("\n")
    return meta, template_text, system_prompt


def seed_defeasibility_edges_prompt(replace_existing: bool = False, note: str = None) -> str:
    """Create or update the active 'defeasibility_edges' row from the prompt files. An existing row
    is left alone unless replace_existing; a row that already matches the files is not changed.
    Returns 'created', 'updated', 'unchanged' or 'skipped'."""
    meta, template_text, system_prompt = prompt_files()
    row = ExtractionPromptTemplate.query.filter_by(
        extraction_type=meta["extraction_type"], concept_type=meta["concept_type"],
        is_active=True).first()
    if row is not None and not replace_existing:
        return "skipped"
    if (row is not None and row.template_text == template_text
            and row.system_prompt == system_prompt
            and row.variable_builders == meta["variable_builders"]
            and row.output_schema == meta["output_schema"]):
        return "unchanged"
    if row is None:
        row = ExtractionPromptTemplate(
            extraction_type=meta["extraction_type"], concept_type=meta["concept_type"],
            is_active=True, version=0, created_by=_SEEDER)
        db.session.add(row)
        status = "created"
    else:
        db.session.add(ExtractionPromptTemplateVersion(
            template_id=row.id, version_number=row.version, template_text=row.template_text,
            variables_schema=row.variables_schema, change_description=note, changed_by=_SEEDER))
        status = "updated"
    row.name = meta["name"]
    row.description = meta["description"]
    row.step_number = meta["step_number"]
    row.pass_type = meta["pass_type"]
    row.domain = meta["domain"]
    row.extractor_file = meta["extractor_file"]
    row.prompt_method = meta["prompt_method"]
    row.template_text = template_text
    row.system_prompt = system_prompt
    row.variable_builders = meta["variable_builders"]
    row.variables_schema = meta["variable_builders"]
    row.output_schema = meta["output_schema"]
    row.source_file = "app/utils/seed_defeasibility_edges_prompt.py"
    row.version = (row.version or 0) + 1
    row.updated_at = datetime.utcnow()
    db.session.commit()
    logger.info("defeasibility_edges prompt %s: id=%s version=%s", status, row.id, row.version)
    return status


if __name__ == '__main__':
    from app import create_app
    args = sys.argv[1:]
    note = args[args.index("--note") + 1] if "--note" in args else None
    with create_app().app_context():
        print(seed_defeasibility_edges_prompt(replace_existing="--replace" in args, note=note))
