"""Offline repair-materials generation, freezing, and answer-key validity checks."""

from .generator import PageInput, build_materials
from .freezer import FreezeError, freeze_dataset, validate_dataset
from .validity import compare_answer, write_validity_outputs

__all__ = [
    "PageInput",
    "build_materials",
    "FreezeError",
    "freeze_dataset",
    "validate_dataset",
    "compare_answer",
    "write_validity_outputs",
]
