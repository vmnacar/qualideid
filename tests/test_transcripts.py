from pathlib import Path

import pytest

from qualideid.config import Config
from qualideid.engine import apply_file, scan_file
from qualideid.store import Store
from qualideid.transcripts import load_transcript


def _deid(store, path, out_dir):
    cfg = Config()
    scan_file(store, path, cfg)
    return apply_file(store, path, out_dir, cfg)


def test_txt_roundtrip(project_db, txt_file, tmp_path):
    store = Store(project_db)
    result = _deid(store, txt_file, tmp_path / "out")
    out = Path(result["out"])
    assert out.suffix == ".txt"
    assert "Sarah Johnson" not in out.read_text(encoding="utf-8")
    store.close()


def test_vtt_preserves_timing(project_db, vtt_file, tmp_path):
    store = Store(project_db)
    result = _deid(store, vtt_file, tmp_path / "out")
    out = Path(result["out"])
    text = out.read_text(encoding="utf-8")
    assert out.suffix == ".vtt"
    assert "WEBVTT" in text
    assert "00:00:00.000 --> 00:00:03.000" in text  # timing preserved
    assert "Sarah Johnson" not in text               # caption text de-identified
    store.close()


def test_srt_preserves_timing(project_db, srt_file, tmp_path):
    store = Store(project_db)
    result = _deid(store, srt_file, tmp_path / "out")
    out = Path(result["out"])
    text = out.read_text(encoding="utf-8")
    assert out.suffix == ".srt"
    assert "00:00:00,000 --> 00:00:03,000" in text
    assert "Sarah Johnson" not in text
    store.close()


def test_docx_roundtrip(project_db, docx_file, tmp_path):
    import docx

    store = Store(project_db)
    result = _deid(store, docx_file, tmp_path / "out")
    out = Path(result["out"])
    assert out.suffix == ".docx"
    doc = docx.Document(str(out))
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "Sarah Johnson" not in body
    assert len(doc.paragraphs) == 2  # paragraph structure preserved
    store.close()


def test_unsupported_format(tmp_path):
    bad = tmp_path / "thing.xyz"
    bad.write_text("data", encoding="utf-8")
    with pytest.raises(ValueError):
        load_transcript(bad)


def test_corrupt_docx_raises_valueerror(tmp_path):
    # A .docx name with garbage content must raise a handled ValueError, not a
    # raw python-docx PackageNotFoundError.
    bad = tmp_path / "broken.docx"
    bad.write_bytes(b"this is not a valid docx package")
    with pytest.raises(ValueError):
        load_transcript(bad)
