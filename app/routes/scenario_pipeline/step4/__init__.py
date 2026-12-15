"""
Step 4: Whole-Case Synthesis

Package initialization. Defines the 'step4' blueprint and registers all
sub-module routes.

Three-Part Synthesis:
  Part A: Code Provisions (References section)
  Part B: Questions & Conclusions
  Part C: Cross-Section Synthesis
"""

from flask import Blueprint

from app.services.step4_synthesis.config import (  # noqa: F401
    STEP4_SECTION_TYPE, STEP4_DEFAULT_MODEL, STEP4_POWERFUL_MODEL,
    STEP4_EXTRACTION_TYPES, reset_step4_case_features,
)

bp = Blueprint('step4', __name__, url_prefix='/scenario_pipeline')

# --- Import helpers used as callbacks for sub-module registration ---
from app.routes.scenario_pipeline.step4.helpers import (  # noqa: E402
    get_all_case_entities,
    load_phase2_data,
    build_entity_foundation_for_phase4,
    load_canonical_points_for_phase4,
    load_conclusions_for_phase4,
    get_transformation_type_for_phase4,
    load_causal_links_for_phase4,
)

# --- Register route sub-modules defined in this package ---
from app.routes.scenario_pipeline.step4.views import register_view_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.entity_mgmt import register_entity_mgmt_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.provisions import register_provision_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.precedents import register_precedent_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.qc_extraction import register_qc_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.entity_analysis import register_entity_analysis_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.synthesis import register_synthesis_routes  # noqa: E402

register_view_routes(bp)
register_entity_mgmt_routes(bp)
register_provision_routes(bp)
register_precedent_routes(bp)
register_qc_routes(bp)
register_entity_analysis_routes(bp)
register_synthesis_routes(bp)

# --- Register callback-based sub-modules (existing step4_*.py files, now in step4/) ---
from app.routes.scenario_pipeline.step4.questions import register_question_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.conclusions import register_conclusion_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.transformation import register_transformation_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.rich_analysis import register_rich_analysis_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.phase3 import register_phase3_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.phase4 import register_phase4_routes  # noqa: E402
from app.routes.scenario_pipeline.step4.complete_synthesis import register_complete_synthesis_routes  # noqa: E402

register_question_routes(bp, get_all_case_entities)
register_conclusion_routes(bp, get_all_case_entities)
register_transformation_routes(bp, get_all_case_entities)
register_rich_analysis_routes(bp, get_all_case_entities)
register_phase3_routes(bp, get_all_case_entities, load_phase2_data)
register_phase4_routes(
    bp,
    build_entity_foundation_for_phase4,
    load_canonical_points_for_phase4,
    load_conclusions_for_phase4,
    get_transformation_type_for_phase4,
    load_causal_links_for_phase4
)
register_complete_synthesis_routes(
    bp,
    build_entity_foundation_for_phase4,
    load_canonical_points_for_phase4,
    load_conclusions_for_phase4,
    get_transformation_type_for_phase4,
    load_causal_links_for_phase4
)
