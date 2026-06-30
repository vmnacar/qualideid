"""SQLite backed project store.

Holds the detected entities and their de-identification decisions, the files
scanned, and an audit log. The store is what makes pseudonyms consistent: an
entity is keyed by (type, normalized surface), so the same name seen in different
files maps to the same pseudonym.

Security: every SQL statement uses bound parameters, never string formatting, so
the contents of a transcript can never be interpreted as SQL (no injection). The
store file holds the mapping from real identifiers to pseudonyms and is therefore
sensitive; protect it like the source data.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import Config
from .models import Action, Entity, EntityType, Status
from .pseudonyms import make_pseudonym, normalize_surface

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    surface TEXT NOT NULL,
    normalized TEXT NOT NULL,
    action TEXT NOT NULL,
    replacement TEXT NOT NULL,
    status TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    seq INTEGER,
    UNIQUE (type, normalized)
);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    scanned_at TEXT NOT NULL,
    n_entities INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- entities -------------------------------------------------------------

    def add_or_get_entity(
        self, etype: EntityType, surface: str, config: Config
    ) -> Entity:
        """Insert a new entity or bump the count of an existing one.

        New pseudonym entities get the next sequence number for their type. The
        whole operation runs in a single transaction.
        """
        normalized = normalize_surface(surface)
        cur = self._conn.execute(
            "SELECT * FROM entities WHERE type = ? AND normalized = ?",
            (etype.value, normalized),
        )
        row = cur.fetchone()
        if row is not None:
            self._conn.execute(
                "UPDATE entities SET count = count + 1 WHERE id = ?", (row["id"],)
            )
            self._conn.commit()
            return self._row_to_entity(self._get_row(row["id"]))

        action = config.action_for(etype)
        seq = None
        replacement = ""
        if action is Action.PSEUDONYM:
            seq = self._next_seq(etype)
            replacement = make_pseudonym(config.label_for(etype), seq)
        elif action in (Action.REDACT, Action.LABEL):
            replacement = f"[{etype.value}]"
        else:  # KEEP
            replacement = surface

        cur = self._conn.execute(
            "INSERT INTO entities (type, surface, normalized, action, replacement, status, count, seq) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
            (etype.value, surface, normalized, action.value, replacement, Status.PENDING.value, seq),
        )
        self._conn.commit()
        return self._row_to_entity(self._get_row(cur.lastrowid))

    def _next_seq(self, etype: EntityType) -> int:
        cur = self._conn.execute(
            "SELECT COALESCE(MAX(seq), 0) AS m FROM entities WHERE type = ? AND seq IS NOT NULL",
            (etype.value,),
        )
        return int(cur.fetchone()["m"]) + 1

    def get_entity(self, entity_id: int) -> Entity | None:
        row = self._get_row(entity_id)
        return self._row_to_entity(row) if row else None

    def list_entities(
        self, etype: EntityType | None = None, status: Status | None = None
    ) -> list[Entity]:
        clauses = []
        params: list = []
        if etype is not None:
            clauses.append("type = ?")
            params.append(etype.value)
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        cur = self._conn.execute(
            f"SELECT * FROM entities{where} ORDER BY type, seq, id", params
        )
        return [self._row_to_entity(r) for r in cur.fetchall()]

    def set_decision(
        self,
        entity_id: int,
        action: Action | None = None,
        replacement: str | None = None,
        status: Status | None = None,
    ) -> Entity:
        row = self._get_row(entity_id)
        if row is None:
            raise KeyError(f"no entity with id {entity_id}")
        new_action = action.value if action else row["action"]
        new_status = status.value if status else row["status"]
        new_replacement = replacement if replacement is not None else row["replacement"]
        # If switching to redact or label and no explicit replacement, recompute.
        if action in (Action.REDACT, Action.LABEL) and replacement is None:
            new_replacement = f"[{row['type']}]"
        self._conn.execute(
            "UPDATE entities SET action = ?, replacement = ?, status = ? WHERE id = ?",
            (new_action, new_replacement, new_status, entity_id),
        )
        self._conn.commit()
        self.audit("set_decision", f"entity {entity_id} action={new_action} status={new_status}")
        return self._row_to_entity(self._get_row(entity_id))

    def merge(self, into_id: int, from_id: int) -> None:
        """Alias one entity to another so both surfaces map to the same pseudonym."""
        into = self._get_row(into_id)
        frm = self._get_row(from_id)
        if into is None or frm is None:
            raise KeyError("both entities must exist to merge")
        self._conn.execute(
            "UPDATE entities SET action = ?, replacement = ?, status = ? WHERE id = ?",
            (into["action"], into["replacement"], Status.APPROVED.value, from_id),
        )
        self._conn.commit()
        self.audit("merge", f"entity {from_id} merged into {into_id}")

    def approve_all(self, etype: EntityType | None = None) -> int:
        params: list = [Status.APPROVED.value]
        where = ""
        if etype is not None:
            where = " WHERE type = ?"
            params.append(etype.value)
        cur = self._conn.execute(f"UPDATE entities SET status = ?{where}", params)
        self._conn.commit()
        self.audit("approve_all", f"type={etype.value if etype else 'all'} rows={cur.rowcount}")
        return cur.rowcount

    def decision_map(self, only_approved: bool = False) -> list[Entity]:
        """Entities that will cause a substitution on apply (excludes keep/reject)."""
        entities = self.list_entities()
        out = []
        for e in entities:
            if e.action is Action.KEEP or e.status is Status.REJECTED:
                continue
            if only_approved and e.status is not Status.APPROVED:
                continue
            out.append(e)
        return out

    # --- files and audit ------------------------------------------------------

    def record_file(self, path: str, n_entities: int) -> None:
        self._conn.execute(
            "INSERT INTO files (path, scanned_at, n_entities) VALUES (?, ?, ?)",
            (path, _now(), n_entities),
        )
        self._conn.commit()
        self.audit("scan", f"file={path} entities={n_entities}")

    def audit(self, kind: str, detail: str) -> None:
        self._conn.execute(
            "INSERT INTO audit (ts, kind, detail) VALUES (?, ?, ?)",
            (_now(), kind, detail),
        )
        self._conn.commit()

    def audit_log(self) -> list[dict]:
        cur = self._conn.execute("SELECT ts, kind, detail FROM audit ORDER BY id")
        return [dict(r) for r in cur.fetchall()]

    # --- internals ------------------------------------------------------------

    def _get_row(self, entity_id: int):
        return self._conn.execute(
            "SELECT * FROM entities WHERE id = ?", (entity_id,)
        ).fetchone()

    @staticmethod
    def _row_to_entity(row) -> Entity:
        return Entity(
            id=row["id"],
            type=EntityType(row["type"]),
            surface=row["surface"],
            normalized=row["normalized"],
            action=Action(row["action"]),
            replacement=row["replacement"],
            status=Status(row["status"]),
            count=row["count"],
        )
