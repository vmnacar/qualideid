"""Command line interface for QualiDeID."""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from pathlib import Path
from typing import Optional

import typer

from . import __version__
from .config import Config, load_config
from .engine import apply_file, scan_file
from .models import Action, EntityType, Status
from .store import Store

app = typer.Typer(
    add_completion=False,
    help="De-identify and consistently pseudonymize qualitative research transcripts, locally.",
)


def _config(config_file: Optional[Path], backend: Optional[str], use_llm: bool) -> Config:
    try:
        cfg = load_config(config_file)
    except (FileNotFoundError, ValueError) as exc:
        raise typer.BadParameter(str(exc))
    updates = {}
    if backend is not None:
        updates["backend"] = backend
    if use_llm:
        updates["use_llm"] = True
    if updates:
        try:
            cfg = replace(cfg, **updates).validated()
        except ValueError as exc:
            raise typer.BadParameter(str(exc))
    return cfg


def _open_store(project: Path) -> Store:
    if project.parent and not project.parent.exists():
        project.parent.mkdir(parents=True, exist_ok=True)
    return Store(project)


@app.command()
def scan(
    files: list[Path] = typer.Argument(..., help="Transcript files (.txt, .docx, .vtt, .srt)."),
    project: Path = typer.Option(..., "--project", "-p", help="Project store (SQLite file)."),
    config_file: Optional[Path] = typer.Option(None, "--config"),
    backend: Optional[str] = typer.Option(None, "--backend", help="builtin (default) or presidio."),
    use_llm: bool = typer.Option(False, "--llm", help="Add a local LLM quasi identifier pass."),
) -> None:
    """Detect identifiers in transcripts and record them in the project store."""
    cfg = _config(config_file, backend, use_llm)
    store = _open_store(project)
    try:
        total = 0
        for f in files:
            if not f.is_file():
                typer.secho(f"warning: skipping missing file {f}", fg=typer.colors.YELLOW, err=True)
                continue
            try:
                result = scan_file(store, f, cfg)
            except (ValueError, OSError) as exc:
                typer.secho(f"error scanning {f}: {exc}", fg=typer.colors.RED, err=True)
                continue
            total += result["entities"]
            typer.echo(f"scanned {f}  ({result['entities']} entity mentions)")
        pending = len(store.list_entities(status=Status.PENDING))
        typer.echo(f"done. {pending} distinct entities pending review in {project}")
    finally:
        store.close()


@app.command()
def entities(
    project: Path = typer.Option(..., "--project", "-p"),
    type_: Optional[str] = typer.Option(None, "--type", help="Filter by entity type."),
    status: Optional[str] = typer.Option(None, "--status", help="Filter by status."),
    csv_out: Optional[Path] = typer.Option(None, "--csv", help="Write the list to CSV."),
) -> None:
    """List detected entities and their proposed replacements."""
    store = _open_store(project)
    try:
        etype = _parse_type(type_)
        st = _parse_status(status)
        rows = store.list_entities(etype, st)
        if csv_out is not None:
            _write_entities_csv(rows, csv_out)
            typer.echo(f"wrote {len(rows)} entities to {csv_out}")
            return
        if not rows:
            typer.echo("(no entities)")
        for e in rows:
            typer.echo(
                f"{e.id:>4}  {e.type.value:<10} {e.status.value:<8} {e.action.value:<9} "
                f"x{e.count:<3} {e.surface!r} -> {e.effective_replacement()!r}"
            )
    finally:
        store.close()


@app.command()
def set_(
    project: Path = typer.Option(..., "--project", "-p"),
    id_: int = typer.Option(..., "--id", help="Entity id to change."),
    action: Optional[str] = typer.Option(None, "--action", help="pseudonym|redact|label|keep."),
    replacement: Optional[str] = typer.Option(None, "--replacement", help="Custom replacement text."),
    status: Optional[str] = typer.Option(None, "--status", help="approved|rejected|pending."),
) -> None:
    """Change the decision for one entity (action, replacement, or status)."""
    store = _open_store(project)
    try:
        try:
            entity = store.set_decision(
                id_,
                action=_parse_action(action),
                replacement=replacement,
                status=_parse_status(status),
            )
        except KeyError as exc:
            raise typer.BadParameter(str(exc))
        typer.echo(f"updated {entity.id}: {entity.surface!r} -> {entity.effective_replacement()!r} ({entity.status.value})")
    finally:
        store.close()


# Typer maps the function name to the command; expose it as "set".
app.command(name="set")(set_)


@app.command()
def merge(
    project: Path = typer.Option(..., "--project", "-p"),
    into: int = typer.Option(..., "--into", help="Entity id to keep."),
    from_: int = typer.Option(..., "--from", help="Entity id to alias into --into."),
) -> None:
    """Merge two entities so both surfaces map to the same pseudonym."""
    store = _open_store(project)
    try:
        try:
            store.merge(into, from_)
        except KeyError as exc:
            raise typer.BadParameter(str(exc))
        typer.echo(f"merged {from_} into {into}")
    finally:
        store.close()


@app.command()
def approve(
    project: Path = typer.Option(..., "--project", "-p"),
    type_: Optional[str] = typer.Option(None, "--type", help="Only approve this type."),
) -> None:
    """Approve all pending decisions (optionally for one type)."""
    store = _open_store(project)
    try:
        n = store.approve_all(_parse_type(type_))
        typer.echo(f"approved {n} entities")
    finally:
        store.close()


@app.command()
def apply(
    files: list[Path] = typer.Argument(..., help="Transcript files to de-identify."),
    project: Path = typer.Option(..., "--project", "-p"),
    out: Path = typer.Option(..., "--out", "-o", help="Output directory."),
    approved_only: bool = typer.Option(False, "--approved-only", help="Apply only approved decisions."),
    config_file: Optional[Path] = typer.Option(None, "--config"),
) -> None:
    """Write de-identified copies of transcripts to the output directory."""
    cfg = _config(config_file, None, False)
    store = _open_store(project)
    try:
        for f in files:
            if not f.is_file():
                typer.secho(f"warning: skipping missing file {f}", fg=typer.colors.YELLOW, err=True)
                continue
            try:
                result = apply_file(store, f, out, cfg, only_approved=approved_only)
            except (ValueError, OSError) as exc:
                typer.secho(f"error applying {f}: {exc}", fg=typer.colors.RED, err=True)
                continue
            typer.echo(f"{f} -> {result['out']}  ({result['replacements']} replacements)")
        _write_map(store, Path(out) / "pseudonym_map.csv")
        _write_audit(store, Path(out) / "audit_log.csv")
        typer.echo(f"wrote pseudonym_map.csv and audit_log.csv to {out}")
    finally:
        store.close()


@app.command()
def deid(
    files: list[Path] = typer.Argument(..., help="Transcript files to de-identify end to end."),
    out: Path = typer.Option(..., "--out", "-o", help="Output directory."),
    project: Optional[Path] = typer.Option(None, "--project", "-p", help="Project store (defaults to OUT/qualideid.sqlite)."),
    backend: Optional[str] = typer.Option(None, "--backend"),
    use_llm: bool = typer.Option(False, "--llm"),
    config_file: Optional[Path] = typer.Option(None, "--config"),
) -> None:
    """Scan and de-identify in one step (uses default decisions, no manual review)."""
    cfg = _config(config_file, backend, use_llm)
    out.mkdir(parents=True, exist_ok=True)
    proj = project or (out / "qualideid.sqlite")
    store = _open_store(proj)
    try:
        for f in files:
            if not f.is_file():
                typer.secho(f"warning: skipping missing file {f}", fg=typer.colors.YELLOW, err=True)
                continue
            try:
                scan_file(store, f, cfg)
                result = apply_file(store, f, out, cfg, only_approved=False)
            except (ValueError, OSError) as exc:
                typer.secho(f"error on {f}: {exc}", fg=typer.colors.RED, err=True)
                continue
            typer.echo(f"{f} -> {result['out']}  ({result['replacements']} replacements)")
        _write_map(store, out / "pseudonym_map.csv")
        _write_audit(store, out / "audit_log.csv")
        typer.echo(f"project: {proj}")
    finally:
        store.close()


@app.command()
def map_(
    project: Path = typer.Option(..., "--project", "-p"),
    csv_out: Optional[Path] = typer.Option(None, "--csv"),
) -> None:
    """Show or export the pseudonym map (original -> replacement)."""
    store = _open_store(project)
    try:
        if csv_out is not None:
            _write_map(store, csv_out)
            typer.echo(f"wrote pseudonym map to {csv_out}")
            return
        for e in store.decision_map(only_approved=False):
            typer.echo(f"{e.type.value:<10} {e.surface!r} -> {e.effective_replacement()!r}")
    finally:
        store.close()


app.command(name="map")(map_)


@app.command()
def audit(project: Path = typer.Option(..., "--project", "-p")) -> None:
    """Print the audit log of scans and changes."""
    store = _open_store(project)
    try:
        for row in store.audit_log():
            typer.echo(f"{row['ts']}  {row['kind']:<14} {row['detail']}")
    finally:
        store.close()


@app.command()
def review(project: Path = typer.Option(..., "--project", "-p")) -> None:
    """Interactively review pending entities (approve, reject, or relabel)."""
    store = _open_store(project)
    try:
        pending = store.list_entities(status=Status.PENDING)
        if not pending:
            typer.echo("nothing pending")
            return
        for e in pending:
            typer.echo(f"\n[{e.id}] {e.type.value} {e.surface!r} -> {e.effective_replacement()!r} (seen {e.count}x)")
            choice = typer.prompt("approve / reject / keep / skip", default="approve")
            choice = choice.strip().lower()
            if choice.startswith("a"):
                store.set_decision(e.id, status=Status.APPROVED)
            elif choice.startswith("r"):
                store.set_decision(e.id, status=Status.REJECTED)
            elif choice.startswith("k"):
                store.set_decision(e.id, action=Action.KEEP, status=Status.APPROVED)
            # skip leaves it pending
        typer.echo("review complete")
    finally:
        store.close()


@app.command()
def version() -> None:
    """Print the QualiDeID version."""
    typer.echo(__version__)


# --- helpers -----------------------------------------------------------------

def _parse_type(value: Optional[str]) -> Optional[EntityType]:
    if value is None:
        return None
    try:
        return EntityType(value.upper())
    except ValueError:
        raise typer.BadParameter(f"unknown type {value!r}; one of {[t.value for t in EntityType]}")


def _parse_status(value: Optional[str]) -> Optional[Status]:
    if value is None:
        return None
    try:
        return Status(value.lower())
    except ValueError:
        raise typer.BadParameter(f"unknown status {value!r}; one of {[s.value for s in Status]}")


def _parse_action(value: Optional[str]) -> Optional[Action]:
    if value is None:
        return None
    try:
        return Action(value.lower())
    except ValueError:
        raise typer.BadParameter(f"unknown action {value!r}; one of {[a.value for a in Action]}")


def _write_entities_csv(rows, path: Path) -> None:
    path = Path(path)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "type", "surface", "normalized", "action", "replacement", "status", "count"])
        for e in rows:
            w.writerow([e.id, e.type.value, e.surface, e.normalized, e.action.value, e.effective_replacement(), e.status.value, e.count])


def _write_map(store: Store, path: Path) -> None:
    path = Path(path)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["type", "original", "replacement", "status", "count"])
        for e in store.decision_map(only_approved=False):
            w.writerow([e.type.value, e.surface, e.effective_replacement(), e.status.value, e.count])


def _write_audit(store: Store, path: Path) -> None:
    path = Path(path)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ts", "kind", "detail"])
        for row in store.audit_log():
            w.writerow([row["ts"], row["kind"], row["detail"]])


def main() -> None:
    app()


if __name__ == "__main__":
    main()
