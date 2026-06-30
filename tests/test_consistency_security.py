"""Headline property tests and security tests."""

import time
from pathlib import Path

import pytest

from qualideid.config import Config
from qualideid.engine import apply_file, scan_file
from qualideid.models import EntityType
from qualideid.recognizers import find_spans
from qualideid.store import Store


def test_pseudonyms_consistent_across_files(project_db, tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("My name is Sarah Johnson. I work at Springfield University.", encoding="utf-8")
    f2.write_text("Sarah Johnson also mentioned Springfield University.", encoding="utf-8")

    store = Store(project_db)
    cfg = Config()
    scan_file(store, f1, cfg)
    scan_file(store, f2, cfg)
    out = tmp_path / "out"
    r1 = apply_file(store, f1, out, cfg)
    r2 = apply_file(store, f2, out, cfg)
    t1 = Path(r1["out"]).read_text(encoding="utf-8")
    t2 = Path(r2["out"]).read_text(encoding="utf-8")

    # No originals leak.
    assert "Sarah Johnson" not in t1 and "Sarah Johnson" not in t2
    assert "Springfield University" not in t1 and "Springfield University" not in t2

    # The same identifier maps to the same pseudonym in both files.
    person = next(e for e in store.list_entities(EntityType.PERSON))
    org = next(e for e in store.list_entities(EntityType.ORG))
    assert person.replacement in t1 and person.replacement in t2
    assert org.replacement in t1 and org.replacement in t2
    store.close()


def test_sql_injection_surface_is_safe(project_db):
    store = Store(project_db)
    cfg = Config()
    # A malicious surface must be stored as data, never executed.
    evil = "Robert'); DROP TABLE entities;--"
    store.add_or_get_entity(EntityType.PERSON, evil, cfg)
    # The table still exists and holds the entity.
    rows = store.list_entities(EntityType.PERSON)
    assert any(e.surface == evil for e in rows)
    store.close()


def test_apply_does_not_escape_output_dir(project_db, tmp_path):
    store = Store(project_db)
    cfg = Config()
    src = tmp_path / "src.txt"
    src.write_text("My name is John Smith.", encoding="utf-8")
    out = tmp_path / "out"
    result = apply_file(store, src, out, cfg)
    assert out.resolve() in Path(result["out"]).resolve().parents
    store.close()


def test_recognizers_fast_on_adversarial_input():
    hostile = ("1" * 20000) + ("@" * 5000) + ("A " * 10000)
    start = time.perf_counter()
    find_spans(hostile)
    assert time.perf_counter() - start < 2.0


def test_presidio_backend_graceful_without_install():
    # Selecting presidio when it is not installed must not crash detection.
    from qualideid.pii_backends import presidio_spans

    assert presidio_spans("My name is John Smith.") == [] or isinstance(
        presidio_spans("My name is John Smith."), list
    )


def test_ollama_backend_rejects_bad_scheme():
    from qualideid.pii_backends import OllamaQuasiIdentifier

    with pytest.raises(ValueError):
        OllamaQuasiIdentifier("ftp://localhost", "model", 5.0)
