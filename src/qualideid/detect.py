"""Detection orchestration: run recognizers, optional backends, and de-overlap.

The built in recognizers are always used. Presidio (spaCy based NER) and a local
LLM quasi identifier pass are optional and only run when enabled in config and
available. Overlapping spans are resolved by a priority then length rule so each
character of the text belongs to at most one entity.
"""

from __future__ import annotations

from .config import Config
from .models import EntityType, Span
from .recognizers import find_spans

# Higher priority wins when spans overlap. Direct identifiers outrank names,
# which outrank organizations, locations, dates, and speaker labels.
_PRIORITY = {
    EntityType.SSN: 100,
    EntityType.CREDIT_CARD: 100,
    EntityType.IBAN: 100,
    EntityType.EMAIL: 95,
    EntityType.PHONE: 90,
    EntityType.IP: 90,
    EntityType.URL: 85,
    EntityType.PERSON: 80,
    EntityType.ORG: 70,
    EntityType.LOCATION: 60,
    EntityType.DATE: 50,
    EntityType.SPEAKER: 40,
    EntityType.ID: 30,
    EntityType.MISC: 10,
}


def detect(text: str, config: Config) -> list[Span]:
    spans = list(find_spans(text))

    if config.backend == "presidio":
        from .pii_backends import presidio_spans

        spans.extend(presidio_spans(text))

    if config.use_llm:
        from .pii_backends import OllamaQuasiIdentifier

        backend = OllamaQuasiIdentifier(config.ollama_host, config.ollama_model, config.ollama_timeout)
        if backend.available():
            spans.extend(backend.find(text))

    return merge_spans(spans)


def merge_spans(spans: list[Span]) -> list[Span]:
    """Resolve overlaps and return non overlapping spans sorted by position."""
    # Order by priority then length so the strongest span claims its characters.
    ordered = sorted(
        spans,
        key=lambda s: (_PRIORITY.get(s.type, 0), s.length),
        reverse=True,
    )
    accepted: list[Span] = []
    for span in ordered:
        if span.length <= 0:
            continue
        if any(_overlaps(span, a) for a in accepted):
            continue
        accepted.append(span)
    accepted.sort(key=lambda s: s.start)
    return accepted


def _overlaps(a: Span, b: Span) -> bool:
    return a.start < b.end and b.start < a.end
