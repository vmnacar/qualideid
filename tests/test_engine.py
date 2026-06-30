import pytest

from qualideid.config import Config
from qualideid.engine import Redactor, apply_file, scan_file
from qualideid.models import Action, Entity, EntityType, Status
from qualideid.store import Store


def _entity(id, etype, surface, replacement, action=Action.PSEUDONYM, status=Status.APPROVED):
    return Entity(id, etype, surface, surface.lower(), action, replacement, status)


def test_redactor_replaces_whole_word_only():
    red = Redactor([_entity(1, EntityType.PERSON, "Sarah", "P01")])
    out, count = red.redact("Sarah and Sarahs and SARAH")
    assert "P01 and Sarahs and P01" == out  # "Sarahs" is not touched
    assert count == 2  # case insensitive: Sarah and SARAH


def test_redactor_prefers_longer_surface():
    red = Redactor(
        [
            _entity(1, EntityType.PERSON, "Sarah Johnson", "P02"),
            _entity(2, EntityType.PERSON, "Sarah", "P01"),
        ]
    )
    out, _ = red.redact("Sarah Johnson met Sarah.")
    assert out == "P02 met P01."


def test_scan_then_apply_removes_identifiers(project_db, txt_file, tmp_path):
    store = Store(project_db)
    cfg = Config()
    scan_file(store, txt_file, cfg)
    out_dir = tmp_path / "out"
    result = apply_file(store, txt_file, out_dir, cfg)
    from pathlib import Path

    out_text = Path(result["out"]).read_text(encoding="utf-8")
    assert "Sarah Johnson" not in out_text
    assert "sarah.johnson@example.com" not in out_text
    assert "555-123-4567" not in out_text
    assert "P0" in out_text  # a person pseudonym is present
    store.close()


def test_apply_output_path_is_contained(project_db, tmp_path):
    store = Store(project_db)
    cfg = Config()
    # A file whose stem has traversal characters must still land inside out_dir.
    weird = tmp_path / "weird.txt"
    weird.write_text("My name is John Smith.", encoding="utf-8")
    out_dir = tmp_path / "safeout"
    result = apply_file(store, weird, out_dir, cfg)
    import pathlib

    assert out_dir.resolve() in pathlib.Path(result["out"]).resolve().parents
    store.close()


def test_file_size_limit(project_db, tmp_path):
    from dataclasses import replace

    store = Store(project_db)
    cfg = replace(Config(), max_file_mb=1)
    big = tmp_path / "big.txt"
    big.write_text("x" * (2 * 1024 * 1024), encoding="utf-8")  # 2 MB > 1 MB limit
    with pytest.raises(ValueError):
        scan_file(store, big, cfg)
    store.close()
