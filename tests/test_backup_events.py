import json

from lib.wire import read_jsonl
from services.evaluator.backup_events import publish_checks


def test_evaluator_emits_validated_check_once_and_recovery(tmp_path):
    checks = tmp_path / "checks"
    checks.mkdir()
    output = tmp_path / "events.jsonl"
    record = {"schema": "backup-check/1", "vm": "app-01", "snapshot_id": "abc",
              "baseline_sha256": "a" * 64, "detected_at": "2026-12-17T00:00:00Z",
              "status": "mismatch", "expected_files": 2, "matched_files": 1,
              "missing_files": 1, "changed_files": 0, "extra_files": 0}
    path = checks / "check-app-01.json"
    path.write_text(json.dumps(record))
    publish_checks(checks, output)
    publish_checks(checks, output)
    events = read_jsonl(output)
    assert len(events) == 1 and events[0]["schema"] == "backup-event/1"
    record.update(status="verified", snapshot_id="def", matched_files=2, missing_files=0)
    path.write_text(json.dumps(record))
    publish_checks(checks, output)
    assert [e["status"] for e in read_jsonl(output)] == ["mismatch", "verified"]


def test_evaluator_ignores_invalid_check(tmp_path):
    checks = tmp_path / "checks"
    checks.mkdir()
    (checks / "check-app-01.json").write_text('{"schema":"backup-check/1"}')
    output = tmp_path / "events.jsonl"
    publish_checks(checks, output)
    assert not output.exists()


def test_event_reaches_dashboard_api(tmp_path):
    from dash.puller import ingest_local
    from dash.app import create_app
    m3 = tmp_path / "m3"
    m3.mkdir()
    event = {"schema": "backup-event/1", "vm": "db-01", "snapshot_id": "abc",
             "baseline_sha256": "a" * 64, "detected_at": "2026-12-17T00:00:00Z",
             "status": "mismatch", "expected_files": 2, "matched_files": 1,
             "missing_files": 1, "changed_files": 0, "extra_files": 0}
    (m3 / "backup-events.jsonl").write_text(json.dumps(event) + "\n")
    root = tmp_path / "dash"
    ingest_local(m3, root)
    records = create_app(root).test_client().get("/api/backup-events").get_json()["events"]
    assert records == [event]
