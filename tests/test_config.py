import pytest

from qualideid.config import Config, load_config
from qualideid.models import Action, EntityType


def test_defaults_action_and_label():
    cfg = Config()
    assert cfg.action_for(EntityType.PERSON) is Action.PSEUDONYM
    assert cfg.action_for(EntityType.EMAIL) is Action.REDACT
    assert cfg.action_for(EntityType.DATE) is Action.KEEP
    assert cfg.label_for(EntityType.PERSON) == "P"
    assert cfg.label_for(EntityType.ORG) == "ORG"


def test_validated_rejects_bad_backend_and_action():
    with pytest.raises(ValueError):
        Config(backend="magic").validated()
    with pytest.raises(ValueError):
        Config(actions={"PERSON": "explode"}).validated()


def test_max_file_clamped():
    assert Config(max_file_mb=99999).validated().max_file_mb <= 200


def test_load_config_env(monkeypatch):
    monkeypatch.setenv("QUALIDEID_BACKEND", "builtin")
    monkeypatch.setenv("QUALIDEID_OLLAMA_HOST", "http://localhost:1234")
    cfg = load_config()
    assert cfg.backend == "builtin"
    assert cfg.ollama_host == "http://localhost:1234"


def test_load_config_toml(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(
        '[qualideid]\nbackend = "builtin"\n\n[qualideid.actions]\nDATE = "redact"\n',
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.action_for(EntityType.DATE) is Action.REDACT
    # untouched types keep their defaults
    assert cfg.action_for(EntityType.PERSON) is Action.PSEUDONYM
