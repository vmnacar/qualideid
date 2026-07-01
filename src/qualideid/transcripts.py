"""Read transcripts for scanning and write de-identified output, by format.

Supported formats: plain text (.txt), Word (.docx), WebVTT (.vtt), and SubRip
(.srt). For VTT and SRT only the caption text is de-identified; timing lines and
cue identifiers are preserved. For DOCX, paragraph structure is preserved.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

TEXT_SUFFIXES = {".txt", ".text", ".md"}
DOCX_SUFFIXES = {".docx"}
VTT_SUFFIXES = {".vtt"}
SRT_SUFFIXES = {".srt"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | DOCX_SUFFIXES | VTT_SUFFIXES | SRT_SUFFIXES


class Redactor(Protocol):
    def redact(self, text: str) -> tuple[str, int]: ...


class TranscriptDoc:
    """Base class. Subclasses know how to read text and write redacted output."""

    out_suffix = ".txt"

    @property
    def text(self) -> str:  # pragma: no cover - overridden
        raise NotImplementedError

    def write_redacted(self, redactor: "Redactor", out_path: Path) -> int:  # pragma: no cover
        raise NotImplementedError


class TxtDoc(TranscriptDoc):
    out_suffix = ".txt"

    def __init__(self, content: str) -> None:
        self._content = content

    @classmethod
    def load(cls, path: Path) -> "TxtDoc":
        return cls(path.read_text(encoding="utf-8", errors="replace"))

    @property
    def text(self) -> str:
        return self._content

    def write_redacted(self, redactor: "Redactor", out_path: Path) -> int:
        new_text, count = redactor.redact(self._content)
        out_path.write_text(new_text, encoding="utf-8")
        return count


class DocxDoc(TranscriptDoc):
    out_suffix = ".docx"

    def __init__(self, document) -> None:
        self._doc = document

    @classmethod
    def load(cls, path: Path) -> "DocxDoc":
        import docx

        # python-docx raises PackageNotFoundError (and other errors) on a file
        # that is not a valid .docx. Convert any failure into a ValueError so the
        # caller reports it as a skipped file instead of crashing.
        try:
            return cls(docx.Document(str(path)))
        except Exception as exc:  # noqa: BLE001 - untrusted file, any failure means bad input
            raise ValueError(f"not a valid .docx file ({path.name}): {exc}") from exc

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self._doc.paragraphs)

    def write_redacted(self, redactor: "Redactor", out_path: Path) -> int:
        total = 0
        for para in self._doc.paragraphs:
            if not para.text:
                continue
            new_text, count = redactor.redact(para.text)
            total += count
            if new_text == para.text:
                continue
            # Replace the paragraph text while keeping the paragraph itself. The
            # first run takes the new text; the rest are cleared.
            if para.runs:
                para.runs[0].text = new_text
                for run in para.runs[1:]:
                    run.text = ""
            else:
                para.add_run(new_text)
        self._doc.save(str(out_path))
        return total


class CaptionDoc(TranscriptDoc):
    """Shared logic for VTT and SRT: redact only the caption text lines."""

    def __init__(self, lines: list[str], text_indices: list[int], suffix: str) -> None:
        self._lines = lines
        self._text_indices = text_indices
        self.out_suffix = suffix

    @classmethod
    def load(cls, path: Path) -> "CaptionDoc":
        content = path.read_text(encoding="utf-8", errors="replace")
        lines = content.split("\n")
        text_indices = _caption_text_lines(lines)
        return cls(lines, text_indices, path.suffix.lower())

    @property
    def text(self) -> str:
        return "\n".join(self._lines[i] for i in self._text_indices)

    def write_redacted(self, redactor: "Redactor", out_path: Path) -> int:
        total = 0
        new_lines = list(self._lines)
        for i in self._text_indices:
            new_text, count = redactor.redact(new_lines[i])
            new_lines[i] = new_text
            total += count
        out_path.write_text("\n".join(new_lines), encoding="utf-8")
        return total


def _caption_text_lines(lines: list[str]) -> list[int]:
    """Indices of caption text lines (those following a timing line in a cue)."""
    indices: list[int] = []
    in_text = False
    for i, line in enumerate(lines):
        if line.strip() == "":
            in_text = False
            continue
        if "-->" in line:
            in_text = True
            continue
        if in_text:
            indices.append(i)
    return indices


def load_transcript(path: str | Path) -> TranscriptDoc:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return TxtDoc.load(p)
    if suffix in DOCX_SUFFIXES:
        return DocxDoc.load(p)
    if suffix in VTT_SUFFIXES or suffix in SRT_SUFFIXES:
        return CaptionDoc.load(p)
    raise ValueError(
        f"unsupported transcript type: {suffix!r} (supported: {sorted(SUPPORTED_SUFFIXES)})"
    )
