"""Compatibility imports for scripts using the original Step 4 module."""

from app.services.step4_synthesis.config import (
    STEP4_DEFAULT_MODEL,
    STEP4_EXTRACTION_TYPES,
    STEP4_POWERFUL_MODEL,
    STEP4_SECTION_TYPE,
    reset_step4_case_features,
)

__all__ = [
    "STEP4_DEFAULT_MODEL", "STEP4_EXTRACTION_TYPES", "STEP4_POWERFUL_MODEL",
    "STEP4_SECTION_TYPE", "reset_step4_case_features",
]
