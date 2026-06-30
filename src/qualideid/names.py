"""Name gazetteer and common word stop list for the built in recognizer.

The given name list is loaded from a packaged data file. The stop list holds
capitalized words that often start sentences or are common nouns, so the
capitalized token heuristics do not flag them as names.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

# Words that are frequently capitalized but are not names. Kept small and focused
# on the highest frequency false positives for the capitalized token heuristic.
STOP_WORDS = {
    "the", "a", "an", "and", "but", "or", "if", "then", "so", "because",
    "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them",
    "this", "that", "these", "those", "here", "there", "when", "where", "why",
    "what", "who", "how", "yes", "no", "okay", "ok", "well", "right", "sure",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
    "interviewer", "interviewee", "respondent", "participant", "moderator",
    "facilitator", "researcher", "speaker", "narrator", "subject",
    "mr", "mrs", "ms", "miss", "dr", "prof", "professor", "sir", "madam",
}


@lru_cache(maxsize=1)
def first_names() -> frozenset[str]:
    """Load the bundled set of common given names (lower cased)."""
    text = resources.files("qualideid.data").joinpath("first_names.txt").read_text(
        encoding="utf-8"
    )
    names: set[str] = set()
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.add(line.lower())
    return frozenset(names)


def is_given_name(token: str) -> bool:
    return token.lower() in first_names()


def is_stop_word(token: str) -> bool:
    return token.lower() in STOP_WORDS
