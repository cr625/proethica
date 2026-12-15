"""
Case Synthesizer (Step 4) -- unified case synthesis pipeline.

The public surface is re-exported below, so `from app.services.case_synthesizer
import X` resolves for every public name. This includes the case_synthesis_models
dataclasses, re-exported for backward compatibility (consumers import
EntityFoundation / CaseNarrative / CaseSynthesisModel / ... from here).

Internals:
  - synthesizer.py  (CaseSynthesizer orchestrator + entity/QC loaders + Phase-2
                    extraction + the synthesize_case entry point)
  - narrative.py    (NarrativeConstructionMixin: Phase-4 narrative construction)
"""

from app.services.step4_synthesis.case_synthesis_models import (  # noqa: F401 -- re-exported for backward compatibility
    EntitySummary, EntityFoundation, TimelineEvent, ScenarioSeeds,
    CaseNarrative, LLMTrace, CausalNormativeLink, QuestionEmergenceAnalysis,
    ResolutionPatternAnalysis, TransformationAnalysis, CaseSynthesisModel,
    SynthesisResult,
)
from .synthesizer import CaseSynthesizer, synthesize_case

__all__ = [
    "CaseSynthesizer",
    "synthesize_case",
    "EntitySummary",
    "EntityFoundation",
    "TimelineEvent",
    "ScenarioSeeds",
    "CaseNarrative",
    "LLMTrace",
    "CausalNormativeLink",
    "QuestionEmergenceAnalysis",
    "ResolutionPatternAnalysis",
    "TransformationAnalysis",
    "CaseSynthesisModel",
    "SynthesisResult",
]
