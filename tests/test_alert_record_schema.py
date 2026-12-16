"""Contract test — test_alert_record_schema: golden fixtures validate against schemas."""
import json
from pathlib import Path

import jsonschema

FIX = Path("tests/fixtures")
SCHEMAS = Path("schemas")


def _load_policy_map() -> dict[tuple[str, str], str]:
    mapping: dict[tuple[str, str], str] = {}
    for raw in Path("policies/alert_policy.txt").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        policy_ref, alert_type, body = line.split("|", 2)
        mapping[(policy_ref, alert_type)] = body
    return mapping


def test_alert_fixtures_validate():
    schema = json.loads((SCHEMAS / "alert_record.json").read_text(encoding="utf-8"))
    assert schema["title"] == "alert/1"
    policy_map = _load_policy_map()

    alert_files = sorted((FIX / "alerts").glob("*.json"))
    assert alert_files, "Expected golden alert fixtures in tests/fixtures/alerts/"
    for path in alert_files:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.validate(fixture, schema)
        key = (fixture["policy_ref"], fixture["type"])
        assert key in policy_map, f"Missing policy entry for {key}"
        assert fixture["policy_text"] == policy_map[key]


def test_alert_jsonl_fixture_validates():
    schema = json.loads((SCHEMAS / "alert_record.json").read_text(encoding="utf-8"))
    lines = [
        ln.strip()
        for ln in (FIX / "alerts" / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert lines, "Expected non-empty tests/fixtures/alerts/alerts.jsonl"
    for line in lines:
        jsonschema.validate(json.loads(line), schema)


def test_snapshots_and_restore_and_heartbeat_fixtures_validate():
    snap_schema = json.loads((SCHEMAS / "snapshots.json").read_text(encoding="utf-8"))
    for path in sorted((FIX / "snapshots").glob("*.json")):
        jsonschema.validate(json.loads(path.read_text(encoding="utf-8")), snap_schema)

    hb_schema = json.loads((SCHEMAS / "heartbeat.json").read_text(encoding="utf-8"))
    for line in (FIX / "ledger" / "hb-app-01.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            jsonschema.validate(json.loads(line), hb_schema)

    restore_schema = json.loads((SCHEMAS / "restore_events.json").read_text(encoding="utf-8"))
    restore_events = [
        json.loads(line)
        for line in (FIX / "restore" / "restore-latest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert restore_events
    for event in restore_events:
        jsonschema.validate(event, restore_schema)
    first_verify_progress = next(
        e for e in restore_events if e["step"] == "verify" and e["status"] == "progress"
    )
    assert "files_total" in first_verify_progress
