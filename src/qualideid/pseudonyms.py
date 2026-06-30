"""Pseudonym formatting.

Pseudonyms are a label prefix plus a zero padded sequence number, allocated
consistently per entity type (P01, P02, ORG1, ...). The sequence numbers are
assigned and persisted by the store, so the same entity always gets the same
pseudonym across files and across runs.
"""

from __future__ import annotations


def make_pseudonym(label_prefix: str, index: int) -> str:
    """Format a pseudonym, for example ('P', 3) -> 'P03'."""
    return f"{label_prefix}{index:02d}"


def normalize_surface(surface: str) -> str:
    """A case folded, whitespace collapsed key used to match repeated mentions."""
    return " ".join(surface.lower().split())
