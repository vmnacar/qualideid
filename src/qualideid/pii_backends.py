"""Optional detection backends. Never required; the built in engine is default.

- presidio_spans: uses Microsoft Presidio (spaCy based NER) if it is installed.
  Returns an empty list if Presidio is not available, so selecting it can never
  crash a run.
- OllamaQuasiIdentifier: asks a local LLM (served by Ollama) to list quasi
  identifiers (employer, unique role, rare place) as exact substrings, which are
  then located in the text. All traffic stays on the configured local host.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .models import EntityType, Span

# Map Presidio entity labels to QualiDeID types.
_PRESIDIO_MAP = {
    "PERSON": EntityType.PERSON,
    "EMAIL_ADDRESS": EntityType.EMAIL,
    "PHONE_NUMBER": EntityType.PHONE,
    "LOCATION": EntityType.LOCATION,
    "NRP": EntityType.MISC,
    "ORGANIZATION": EntityType.ORG,
    "URL": EntityType.URL,
    "IP_ADDRESS": EntityType.IP,
    "US_SSN": EntityType.SSN,
    "CREDIT_CARD": EntityType.CREDIT_CARD,
    "IBAN_CODE": EntityType.IBAN,
    "DATE_TIME": EntityType.DATE,
}

_analyzer = None


def presidio_spans(text: str) -> list[Span]:
    """Run Presidio if available; otherwise return no spans (never raises)."""
    global _analyzer
    try:
        if _analyzer is None:
            from presidio_analyzer import AnalyzerEngine

            _analyzer = AnalyzerEngine()
        results = _analyzer.analyze(text=text, language="en")
    except Exception:
        # Presidio or its spaCy model is not installed, or analysis failed. The
        # built in recognizers still ran, so we simply add nothing here.
        return []
    spans: list[Span] = []
    for r in results:
        etype = _PRESIDIO_MAP.get(r.entity_type, EntityType.MISC)
        spans.append(Span(r.start, r.end, etype, text[r.start : r.end], "presidio"))
    return spans


class OllamaQuasiIdentifier:
    """Find quasi identifiers using a local LLM. Optional and offline to the host."""

    def __init__(self, host: str, model: str, timeout: float) -> None:
        if not host.startswith(("http://", "https://")):
            raise ValueError("ollama host must be an http(s) URL")
        self._host = host.rstrip("/")
        self._model = model
        self._timeout = timeout

    def available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self._host}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=min(self._timeout, 5.0)) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def find(self, text: str) -> list[Span]:
        phrases = self._ask(text)
        spans: list[Span] = []
        for phrase in phrases:
            phrase = phrase.strip()
            if len(phrase) < 3:
                continue
            for m in re.finditer(re.escape(phrase), text):
                spans.append(Span(m.start(), m.end(), EntityType.MISC, phrase, "llm"))
        return spans

    def _ask(self, text: str) -> list[str]:
        prompt = (
            "List the quasi identifiers in the following transcript: employers, "
            "unique job titles, specific institutions, and rare locations that "
            "could re-identify a participant. Reply with a JSON array of exact "
            "substrings copied from the text, nothing else.\n\n"
            f"TRANSCRIPT:\n{text[:6000]}\n\nJSON:"
        )
        payload = json.dumps(
            {"model": self._model, "prompt": prompt, "stream": False, "options": {"temperature": 0.0}}
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self._host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
            return []
        raw = str(body.get("response", ""))
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
        return [str(x) for x in data if isinstance(x, (str, int, float))]
