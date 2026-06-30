"""The de-identification engine: scan files into the store, and apply decisions.

Scanning detects identifiers and records them as entities with consistent
pseudonyms. Applying builds a single replacement map from the approved decisions
and substitutes every mention, so the output never contains an original
identifier that was marked for replacement.
"""

from __future__ import annotations

import re
from pathlib import Path

from .config import Config
from .detect import detect
from .models import Entity
from .pseudonyms import normalize_surface
from .store import Store
from .transcripts import load_transcript


class Redactor:
    """Replaces every occurrence of a set of surfaces with their replacements.

    Matching is case insensitive and bounded by non word characters so partial
    words are never touched. Longer surfaces are tried first so that, for example,
    "Jane Doe" is replaced as a whole rather than just "Jane".
    """

    def __init__(self, entities: list[Entity]) -> None:
        # Map a normalized surface to its replacement, so any casing matches.
        self._map: dict[str, str] = {}
        surfaces: list[str] = []
        for e in entities:
            replacement = e.effective_replacement()
            if replacement == e.surface:
                continue  # keep or rejected: nothing to do
            norm = normalize_surface(e.surface)
            self._map[norm] = replacement
            surfaces.append(e.surface)
        # Longest first so the alternation prefers the most specific surface.
        surfaces = sorted(set(surfaces), key=len, reverse=True)
        if surfaces:
            alternation = "|".join(re.escape(s) for s in surfaces)
            self._pattern: re.Pattern | None = re.compile(
                rf"(?<![\w])(?:{alternation})(?![\w])", re.IGNORECASE
            )
        else:
            self._pattern = None

    def redact(self, text: str) -> tuple[str, int]:
        if self._pattern is None:
            return text, 0
        count = 0

        def repl(m: re.Match) -> str:
            nonlocal count
            replacement = self._map.get(normalize_surface(m.group(0)))
            if replacement is None:
                return m.group(0)
            count += 1
            return replacement

        return self._pattern.sub(repl, text), count


def scan_text(store: Store, text: str, config: Config) -> list[Entity]:
    """Detect identifiers in text and record them as entities."""
    spans = detect(text, config)
    entities: list[Entity] = []
    for span in spans:
        entities.append(store.add_or_get_entity(span.type, span.text, config))
    return entities


def scan_file(store: Store, path: str | Path, config: Config) -> dict:
    """Scan one transcript file into the store. Returns a small summary."""
    path = Path(path)
    _check_size(path, config.max_file_bytes)
    doc = load_transcript(path)
    entities = scan_text(store, doc.text, config)
    store.record_file(str(path), len(entities))
    return {"file": str(path), "entities": len(entities)}


def apply_file(
    store: Store,
    in_path: str | Path,
    out_dir: str | Path,
    config: Config,
    only_approved: bool = False,
) -> dict:
    """Write a de-identified copy of a transcript into out_dir."""
    in_path = Path(in_path)
    _check_size(in_path, config.max_file_bytes)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = load_transcript(in_path)
    redactor = Redactor(store.decision_map(only_approved=only_approved))

    out_path = _safe_out_path(in_path, doc.out_suffix, out_dir)
    replacements = doc.write_redacted(redactor, out_path)
    store.audit("apply", f"{in_path} -> {out_path} replacements={replacements}")
    return {"file": str(in_path), "out": str(out_path), "replacements": replacements}


def _safe_out_path(in_path: Path, suffix: str, out_dir: Path) -> Path:
    """Build an output path inside out_dir, with a sanitized file name."""
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", in_path.stem) or "transcript"
    candidate = (out_dir / f"{stem}.deid{suffix}").resolve()
    base = out_dir.resolve()
    # Containment guard: the output must stay inside out_dir.
    try:
        candidate.relative_to(base)
    except ValueError:
        raise ValueError("refusing to write output outside the output directory")
    return candidate


def _check_size(path: Path, max_bytes: int) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"file not found: {path}")
    if path.stat().st_size > max_bytes:
        raise ValueError(
            f"{path.name} is larger than the {max_bytes} byte limit"
        )
