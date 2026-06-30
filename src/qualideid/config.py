"""Configuration for QualiDeID.

Default actions per entity type, pseudonym label templates, and detection
settings. Loaded from built in defaults, an optional TOML file, and environment
variables. No secrets are stored. The only external setting is the local Ollama
host, used only by the optional LLM quasi identifier pass.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from .models import Action, EntityType

ENV_OLLAMA_HOST = "QUALIDEID_OLLAMA_HOST"
ENV_BACKEND = "QUALIDEID_BACKEND"

DEFAULT_MAX_FILE_MB = 25
ABSOLUTE_MAX_FILE_MB = 200

# Default action for each entity type. Direct identifiers are redacted; names and
# organizations get consistent pseudonyms; dates are kept by default because they
# are often analytically important (change in config to redact if needed).
_DEFAULT_ACTIONS: dict[str, str] = {
    EntityType.PERSON.value: Action.PSEUDONYM.value,
    EntityType.ORG.value: Action.PSEUDONYM.value,
    EntityType.LOCATION.value: Action.PSEUDONYM.value,
    EntityType.SPEAKER.value: Action.KEEP.value,
    EntityType.EMAIL.value: Action.REDACT.value,
    EntityType.PHONE.value: Action.REDACT.value,
    EntityType.URL.value: Action.REDACT.value,
    EntityType.IP.value: Action.REDACT.value,
    EntityType.SSN.value: Action.REDACT.value,
    EntityType.CREDIT_CARD.value: Action.REDACT.value,
    EntityType.IBAN.value: Action.REDACT.value,
    EntityType.ID.value: Action.REDACT.value,
    EntityType.DATE.value: Action.KEEP.value,
    EntityType.MISC.value: Action.REDACT.value,
}

# Pseudonym label prefixes per type. Numbers are appended consistently.
_DEFAULT_LABELS: dict[str, str] = {
    EntityType.PERSON.value: "P",
    EntityType.ORG.value: "ORG",
    EntityType.LOCATION.value: "LOC",
    EntityType.SPEAKER.value: "SPK",
    EntityType.MISC.value: "X",
}


@dataclass(frozen=True)
class Config:
    actions: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_ACTIONS))
    labels: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_LABELS))
    backend: str = "builtin"        # builtin | presidio
    use_llm: bool = False           # optional local LLM quasi identifier pass
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5"
    ollama_timeout: float = 30.0
    max_file_mb: int = DEFAULT_MAX_FILE_MB

    def action_for(self, etype: EntityType) -> Action:
        return Action(self.actions.get(etype.value, Action.REDACT.value))

    def label_for(self, etype: EntityType) -> str:
        return self.labels.get(etype.value, "X")

    def validated(self) -> "Config":
        if self.backend not in {"builtin", "presidio"}:
            raise ValueError(f"unknown backend: {self.backend!r}")
        for etype, action in self.actions.items():
            if action not in {a.value for a in Action}:
                raise ValueError(f"invalid action {action!r} for {etype}")
        max_mb = max(1, min(int(self.max_file_mb), ABSOLUTE_MAX_FILE_MB))
        timeout = max(1.0, min(float(self.ollama_timeout), 600.0))
        return replace(self, max_file_mb=max_mb, ollama_timeout=timeout)

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024


def load_config(toml_path: str | os.PathLike | None = None) -> Config:
    cfg = Config()
    if toml_path is not None:
        p = Path(toml_path)
        if not p.is_file():
            raise FileNotFoundError(f"config file not found: {p}")
        with p.open("rb") as fh:
            data = tomllib.load(fh)
        table = data.get("qualideid", data)
        updates = {}
        for key in ("backend", "use_llm", "ollama_host", "ollama_model", "ollama_timeout", "max_file_mb"):
            if key in table:
                updates[key] = table[key]
        if "actions" in table and isinstance(table["actions"], dict):
            merged = dict(_DEFAULT_ACTIONS)
            merged.update({str(k): str(v) for k, v in table["actions"].items()})
            updates["actions"] = merged
        if "labels" in table and isinstance(table["labels"], dict):
            merged = dict(_DEFAULT_LABELS)
            merged.update({str(k): str(v) for k, v in table["labels"].items()})
            updates["labels"] = merged
        cfg = replace(cfg, **updates)

    env_host = os.environ.get(ENV_OLLAMA_HOST)
    if env_host:
        cfg = replace(cfg, ollama_host=env_host)
    env_backend = os.environ.get(ENV_BACKEND)
    if env_backend:
        cfg = replace(cfg, backend=env_backend)

    return cfg.validated()
