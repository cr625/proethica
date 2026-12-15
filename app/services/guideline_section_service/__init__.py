"""
Service for associating guidelines with document sections, with multi-metric
relevance calculation and explainable reasoning.

The public surface is re-exported below, so `from
app.services.guideline_section_service import GuidelineSectionService` resolves
for every public name. Internals:
  - service.py           (GuidelineSectionService: association/retrieval +
                         world/triple loading + reasoning + search)
  - relevance_scoring.py (RelevanceScoringMixin: term overlap, structural
                         relevance, LLM analysis, final combination, mock fallback)
"""

from .service import GuidelineSectionService

__all__ = ["GuidelineSectionService"]
