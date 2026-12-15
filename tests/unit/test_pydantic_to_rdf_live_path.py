"""Live-path guard for extraction_graph.pydantic_to_rdf_data. The LIVE conversion
path reads module constants (_CONCEPT_CATEGORY_FIELD, _CORE_PARENT); if one goes
missing, every Pass-1/2 store fails at runtime with NameError while a suite that
never exercises the function stays green. This calls the real function end to end
for a role candidate + individual.
"""
from app.services.extraction.extraction_graph import pydantic_to_rdf_data
from app.services.extraction.schemas import (
    CandidateRoleClass, RoleIndividual, MatchDecision,
)


def _md():
    return MatchDecision(matches_existing=False, confidence=0.9, reasoning="new")


def test_role_class_and_individual_convert():
    cls = CandidateRoleClass(
        label="Test Engineer Role",
        definition="A test-only engineering role.",
        match_decision=_md(),
    )
    ind = RoleIndividual(
        name="Engineer T", role_classes=["Test Engineer Role"],
        match_decision=_md(),
    )
    out = pydantic_to_rdf_data(
        classes=[cls], individuals=[ind], concept_type="roles",
        case_id=999, section_type="facts", step_number=1,
    )
    assert out["new_classes"] and out["new_individuals"]
    assert out["new_classes"][0]["label"] == "Test Engineer Role"
