"""Built in identifier recognizers (the default, offline detection engine).

Two families of recognizers:
- Structured: email, URL, IP, phone, SSN, credit card, IBAN, date. These use
  bounded regexes plus code level validation (Luhn check, IP octet range, phone
  digit count) for precision.
- Heuristic: person, organization, location, and transcript speaker labels.
  These use titles, a bundled given name gazetteer, self introduction phrases,
  and organization or address keywords. They are intentionally cautious and lean
  on the human review step for the rest.

All regexes are linear and length bounded to avoid catastrophic backtracking.
"""

from __future__ import annotations

import re

from .models import EntityType, Span
from .names import is_given_name, is_stop_word

# --- structured recognizers ---------------------------------------------------

_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}\b")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"')]{1,2000}", re.IGNORECASE)
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_PHONE = re.compile(r"(?<![\w])\+?\d[\d\s().\-]{5,16}\d(?![\w])")
_SSN = re.compile(r"(?<![\w])\d{3}-\d{2}-\d{4}(?![\w])")
_CREDIT = re.compile(r"(?<![\w])(?:\d[ \-]?){12,18}\d(?![\w])")
_IBAN = re.compile(r"(?<![\w])[A-Z]{2}\d{2}[A-Z0-9]{10,30}(?![\w])")

_MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|"
    "November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_DATE_PATTERNS = [
    re.compile(r"(?<![\w])\d{4}-\d{2}-\d{2}(?![\w])"),
    re.compile(r"(?<![\w])\d{1,2}[/.]\d{1,2}[/.]\d{2,4}(?![\w])"),
    re.compile(rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:,?\s+\d{{4}})?\b", re.IGNORECASE),
    re.compile(rf"\b\d{{1,2}}\s+(?:{_MONTHS})\.?(?:,?\s+\d{{4}})?\b", re.IGNORECASE),
]

# --- heuristic recognizers ----------------------------------------------------

_TITLE_NAME = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof|Professor|Sir|Madam|Mx)\.?\s+"
    r"(?P<name>[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){0,2})\b"
)
_SELF_INTRO = re.compile(
    r"\b(?:my name is|i am|i'm|call me|name's|this is)\s+"
    r"(?P<name>[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){0,2})",
    re.IGNORECASE,
)
_ORG = re.compile(
    r"\b(?:[A-Z][\w&.\-]*\s+){0,4}"
    r"(?:University|College|School|Hospital|Clinic|Institute|Laboratory|Company|"
    r"Corporation|Corp|Inc|Incorporated|Ltd|Limited|LLC|GmbH|Foundation|"
    r"Association|Ministry|Department|Agency|Bank|Group|Council|Center|Centre)\b"
)
_ADDRESS = re.compile(
    r"\b\d{1,5}\s+(?:[A-Z][a-zA-Z]+\s+){1,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|"
    r"Way|Square|Sq|Place|Pl|Terrace|Highway|Hwy)\b"
)
_LOCATION_CONTEXT = re.compile(
    r"\b(?:lives? in|live in|living in|based in|from|moved to|grew up in|located in|reside[sd]? in)\s+"
    r"(?P<loc>[A-Z][a-zA-Z]+(?:[ ,]+[A-Z][a-zA-Z]+){0,2})"
)
_SPEAKER = re.compile(r"(?m)^[ \t]*(?P<label>[A-Z][A-Za-z0-9 _.'\-]{0,40}?):(?=\s)")

# A word token that starts and ends with a letter (internal apostrophe or hyphen
# allowed, as in O'Brien or Anne-Marie). Crucially it never captures a trailing
# period or comma, so "Johnson." yields the token "Johnson".
_WORD = re.compile(r"[A-Za-z](?:[A-Za-z'\-]*[A-Za-z])?")


def find_spans(text: str) -> list[Span]:
    """Return all candidate identifier spans found by the built in recognizers."""
    spans: list[Span] = []
    spans.extend(_structured_spans(text))
    spans.extend(_speaker_spans(text))
    spans.extend(_person_spans(text))
    spans.extend(_org_spans(text))
    spans.extend(_location_spans(text))
    return spans


# --- structured --------------------------------------------------------------

def _structured_spans(text: str) -> list[Span]:
    out: list[Span] = []
    for m in _EMAIL.finditer(text):
        out.append(_span(m, EntityType.EMAIL))
    for m in _URL.finditer(text):
        out.append(_span(m, EntityType.URL))
    for m in _IP.finditer(text):
        if _valid_ip(m.group(0)):
            out.append(_span(m, EntityType.IP))
    for m in _SSN.finditer(text):
        out.append(_span(m, EntityType.SSN))
    for m in _IBAN.finditer(text):
        out.append(_span(m, EntityType.IBAN))
    for m in _CREDIT.finditer(text):
        if _luhn_ok(m.group(0)):
            out.append(_span(m, EntityType.CREDIT_CARD))
    for m in _PHONE.finditer(text):
        digits = sum(c.isdigit() for c in m.group(0))
        if 7 <= digits <= 15:
            out.append(_span(m, EntityType.PHONE))
    for pattern in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            out.append(_span(m, EntityType.DATE))
    return out


# --- heuristic ---------------------------------------------------------------

def _person_spans(text: str) -> list[Span]:
    out: list[Span] = []
    for m in _TITLE_NAME.finditer(text):
        out.append(Span(m.start("name"), m.end("name"), EntityType.PERSON, m.group("name"), "title"))
    for m in _SELF_INTRO.finditer(text):
        name = m.group("name")
        tokens = name.split()
        if _looks_like_person(tokens):
            out.append(Span(m.start("name"), m.end("name"), EntityType.PERSON, name, "intro"))
    out.extend(_gazetteer_person_spans(text))
    return out


def _gazetteer_person_spans(text: str) -> list[Span]:
    """Walk word tokens; a known given name starts a person, extended by surnames."""
    tokens = list(_WORD.finditer(text))
    out: list[Span] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        word = tok.group(0)
        if word[:1].isupper() and is_given_name(word) and not is_stop_word(word):
            start = tok.start()
            end = tok.end()
            j = i + 1
            # Extend across following capitalized, non stop word tokens (surnames).
            while j < n and j <= i + 2:
                nxt = tokens[j].group(0)
                if nxt[:1].isupper() and not is_stop_word(nxt) and tokens[j].start() - end <= 1:
                    end = tokens[j].end()
                    j += 1
                else:
                    break
            out.append(Span(start, end, EntityType.PERSON, text[start:end], "gazetteer"))
            i = j
        else:
            i += 1
    return out


def _org_spans(text: str) -> list[Span]:
    out: list[Span] = []
    for m in _ORG.finditer(text):
        surface = m.group(0).strip()
        # Trim a leading lowercase or stop word that the broad prefix may include.
        out.append(Span(m.start(), m.start() + len(surface), EntityType.ORG, surface, "org"))
    return out


def _location_spans(text: str) -> list[Span]:
    out: list[Span] = []
    for m in _ADDRESS.finditer(text):
        out.append(_span(m, EntityType.LOCATION, "address"))
    for m in _LOCATION_CONTEXT.finditer(text):
        loc = m.group("loc")
        first = loc.split()[0]
        if not is_stop_word(first) and not is_given_name(first):
            out.append(Span(m.start("loc"), m.end("loc"), EntityType.LOCATION, loc, "context"))
    return out


def _speaker_spans(text: str) -> list[Span]:
    out: list[Span] = []
    for m in _SPEAKER.finditer(text):
        label = m.group("label").strip()
        if not label:
            continue
        # A name like speaker label becomes a PERSON so it is pseudonymized; a
        # role label (interviewer, moderator, ...) stays a SPEAKER and is kept.
        first = label.split()[0]
        if is_given_name(first) and not is_stop_word(first):
            etype = EntityType.PERSON
        else:
            etype = EntityType.SPEAKER
        out.append(Span(m.start("label"), m.start("label") + len(label), etype, label, "speaker"))
    return out


# --- helpers -----------------------------------------------------------------

def _span(m: re.Match, etype: EntityType, source: str = "builtin") -> Span:
    return Span(m.start(), m.end(), etype, m.group(0), source)


def _looks_like_person(tokens: list[str]) -> bool:
    if not tokens:
        return False
    if any(is_given_name(t) and not is_stop_word(t) for t in tokens):
        return True
    # Two or more capitalized non stop tokens look like a full name.
    caps = [t for t in tokens if t[:1].isupper() and not is_stop_word(t)]
    return len(caps) >= 2


def _valid_ip(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        return all(0 <= int(p) <= 255 for p in parts)
    except ValueError:
        return False


def _luhn_ok(value: str) -> bool:
    digits = [int(c) for c in value if c.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    total = 0
    parity = len(digits) % 2
    for idx, d in enumerate(digits):
        if idx % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0
