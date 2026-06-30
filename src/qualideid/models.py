"""Core data models for QualiDeID."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EntityType(str, Enum):
    PERSON = "PERSON"
    ORG = "ORG"
    LOCATION = "LOCATION"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    URL = "URL"
    IP = "IP"
    DATE = "DATE"
    SSN = "SSN"
    CREDIT_CARD = "CREDIT_CARD"
    IBAN = "IBAN"
    ID = "ID"
    SPEAKER = "SPEAKER"
    MISC = "MISC"


class Action(str, Enum):
    """What to do with a detected entity."""

    PSEUDONYM = "pseudonym"  # replace with a consistent label like P01 or ORG1
    REDACT = "redact"        # replace with a generic [TYPE] tag
    LABEL = "label"          # same as redact but kept distinct for clarity
    KEEP = "keep"            # leave the original text untouched


class Status(str, Enum):
    PENDING = "pending"      # detected, not yet reviewed
    APPROVED = "approved"    # confirmed by a human
    REJECTED = "rejected"    # a false positive; left untouched on apply


@dataclass(frozen=True)
class Span:
    """A detected span of text in a document."""

    start: int
    end: int
    type: EntityType
    text: str
    source: str = "builtin"  # which recognizer found it

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class Entity:
    """A unique entity in the project store, with its de-identification decision."""

    id: int
    type: EntityType
    surface: str          # the exact text as first seen
    normalized: str       # case folded, whitespace collapsed key for matching
    action: Action
    replacement: str      # the text that will be substituted on apply
    status: Status = Status.PENDING
    count: int = 0        # how many times seen across scanned files

    def effective_replacement(self) -> str:
        """The string that apply will substitute for this entity's surface."""
        if self.action is Action.KEEP or self.status is Status.REJECTED:
            return self.surface
        if self.action in (Action.REDACT, Action.LABEL):
            return f"[{self.type.value}]"
        return self.replacement
