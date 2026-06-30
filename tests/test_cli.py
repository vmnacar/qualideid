from pathlib import Path

from typer.testing import CliRunner

from qualideid.cli import app

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip()


def test_deid_end_to_end(txt_file, tmp_path):
    out = tmp_path / "out"
    result = runner.invoke(app, ["deid", str(txt_file), "-o", str(out)])
    assert result.exit_code == 0, result.output
    deid = out / "interview.deid.txt"
    assert deid.is_file()
    text = deid.read_text(encoding="utf-8")
    assert "Sarah Johnson" not in text
    assert "sarah.johnson@example.com" not in text
    assert (out / "pseudonym_map.csv").is_file()
    assert (out / "audit_log.csv").is_file()
    assert (out / "qualideid.sqlite").is_file()


def test_scan_entities_set_apply_flow(txt_file, tmp_path):
    project = tmp_path / "p.sqlite"
    out = tmp_path / "out"

    r = runner.invoke(app, ["scan", str(txt_file), "-p", str(project)])
    assert r.exit_code == 0, r.output

    r = runner.invoke(app, ["entities", "-p", str(project)])
    assert r.exit_code == 0
    assert "Sarah Johnson" in r.stdout

    # Reject the email entity by id 1? Instead approve all then apply.
    r = runner.invoke(app, ["approve", "-p", str(project)])
    assert r.exit_code == 0

    r = runner.invoke(app, ["apply", str(txt_file), "-p", str(project), "-o", str(out)])
    assert r.exit_code == 0, r.output
    deid = out / "interview.deid.txt"
    assert "Sarah Johnson" not in deid.read_text(encoding="utf-8")


def test_set_and_merge(txt_file, tmp_path):
    project = tmp_path / "p.sqlite"
    runner.invoke(app, ["scan", str(txt_file), "-p", str(project)])

    # Set entity 1 to redact.
    r = runner.invoke(app, ["set", "-p", str(project), "--id", "1", "--action", "redact"])
    assert r.exit_code == 0

    # Entities list should be exportable to CSV.
    csv_out = tmp_path / "ents.csv"
    r = runner.invoke(app, ["entities", "-p", str(project), "--csv", str(csv_out)])
    assert r.exit_code == 0
    assert csv_out.is_file()


def test_map_and_audit(txt_file, tmp_path):
    project = tmp_path / "p.sqlite"
    runner.invoke(app, ["scan", str(txt_file), "-p", str(project)])
    r = runner.invoke(app, ["map", "-p", str(project)])
    assert r.exit_code == 0
    r = runner.invoke(app, ["audit", "-p", str(project)])
    assert r.exit_code == 0
    assert "scan" in r.stdout


def test_set_bad_action_errors(txt_file, tmp_path):
    project = tmp_path / "p.sqlite"
    runner.invoke(app, ["scan", str(txt_file), "-p", str(project)])
    r = runner.invoke(app, ["set", "-p", str(project), "--id", "1", "--action", "nope"])
    assert r.exit_code != 0
