"""Resolución de conflictos: clasificación + merge semántico + resolver con LLM."""
from vibesync.conflict.classifier import ConflictClassifier
from vibesync.conflict.merger import MergeOutcome, SemanticMerger
from vibesync.conflict.resolver import ConflictResolver

__all__ = ["ConflictClassifier", "ConflictResolver", "SemanticMerger", "MergeOutcome"]
