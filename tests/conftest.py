"""Shared fixtures for QualiDeID tests."""

from __future__ import annotations

from pathlib import Path

import pytest

SAMPLE_TEXT = (
    "INTERVIEWER: Please introduce yourself.\n"
    "Sarah: My name is Sarah Johnson. You can reach me at sarah.johnson@example.com "
    "or on 555-123-4567. I work at Springfield University and I live in Berlin.\n"
    "INTERVIEWER: Thank you, Sarah Johnson.\n"
)

SECOND_TEXT = "Follow up with Sarah Johnson about Springfield University next week.\n"

VTT_CONTENT = (
    "WEBVTT\n\n"
    "00:00:00.000 --> 00:00:03.000\n"
    "Hello, my name is Sarah Johnson.\n\n"
    "00:00:03.000 --> 00:00:06.000\n"
    "I work at Springfield University.\n"
)

SRT_CONTENT = (
    "1\n"
    "00:00:00,000 --> 00:00:03,000\n"
    "Hello, my name is Sarah Johnson.\n\n"
    "2\n"
    "00:00:03,000 --> 00:00:06,000\n"
    "I work at Springfield University.\n"
)


@pytest.fixture
def project_db(tmp_path: Path) -> Path:
    return tmp_path / "project.sqlite"


@pytest.fixture
def txt_file(tmp_path: Path) -> Path:
    p = tmp_path / "interview.txt"
    p.write_text(SAMPLE_TEXT, encoding="utf-8")
    return p


@pytest.fixture
def vtt_file(tmp_path: Path) -> Path:
    p = tmp_path / "interview.vtt"
    p.write_text(VTT_CONTENT, encoding="utf-8")
    return p


@pytest.fixture
def srt_file(tmp_path: Path) -> Path:
    p = tmp_path / "interview.srt"
    p.write_text(SRT_CONTENT, encoding="utf-8")
    return p


@pytest.fixture
def docx_file(tmp_path: Path) -> Path:
    import docx

    doc = docx.Document()
    doc.add_paragraph("My name is Sarah Johnson.")
    doc.add_paragraph("I work at Springfield University.")
    p = tmp_path / "interview.docx"
    doc.save(str(p))
    return p
