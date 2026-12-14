"""TDD tests for tools/policy_sync.py (--dump and --check) [P-5b]."""
import json
from pathlib import Path

from tools.policy_sync import main


def test_dump_prints_all_alert_clauses(capsys):
    rc = main(["--dump"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "P-5a|mass-change|" in out
    assert "P-5a|blob-delete-attempt|" in out
    assert "P-5a|fw-drop|" in out
    assert "P-5a|credential-abuse|" in out
    assert "P-5c|sensor-offline|" in out


def test_check_passes_on_frozen_policy_and_golden_fixtures(capsys):
    rc = main(["--check", "--alerts", "tests/fixtures/alerts/alerts.jsonl"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "0 drift" in out


def test_check_detects_alert_policy_drift_from_policy_md(tmp_path, capsys):
    drifted = tmp_path / "alert_policy.txt"
    drifted.write_text(
        "P-5a|mass-change|Hand-edited text that does not match policies/policy.md.\n",
        encoding="utf-8",
    )
    rc = main(["--check", "--alert-policy", str(drifted)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "DRIFT" in out


def test_check_detects_drifted_alert_record(tmp_path, capsys):
    bad_alert = json.loads(
        Path("tests/fixtures/alerts/mass-change.json").read_text(encoding="utf-8")
    )
    bad_alert["policy_text"] = "Drifted alert body text"
    alerts_file = tmp_path / "alerts.jsonl"
    alerts_file.write_text(json.dumps(bad_alert) + "\n", encoding="utf-8")

    rc = main(["--check", "--alerts", str(alerts_file)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "DRIFT" in out


def test_check_detects_unknown_policy_ref_in_alert(tmp_path, capsys):
    bad_alert = json.loads(
        Path("tests/fixtures/alerts/mass-change.json").read_text(encoding="utf-8")
    )
    bad_alert["policy_ref"] = "P-99"
    alerts_file = tmp_path / "alerts.jsonl"
    alerts_file.write_text(json.dumps(bad_alert) + "\n", encoding="utf-8")

    rc = main(["--check", "--alerts", str(alerts_file)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "DRIFT" in out
