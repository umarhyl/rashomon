import json
from pathlib import Path

import jsonschema
import pytest


def test_backup_event_contract_rejects_unverified_claims():
    schema = json.loads(Path("schemas/backup_event.json").read_text(encoding="utf-8"))
    event = {"schema": "backup-event/1", "vm": "app-01", "snapshot_id": "abc123",
             "baseline_sha256": "a" * 64, "detected_at": "2026-12-17T00:00:00Z",
             "status": "mismatch", "expected_files": 321, "matched_files": 320,
             "missing_files": 1, "changed_files": 0, "extra_files": 0}
    jsonschema.validate(event, schema)
    for change in ({"schema": "alert/1"}, {"status": "healthy"}, {"matched_files": -1},
                   {"baseline_sha256": ""}, {"vm": "bkup-01"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**event, **change}, schema)


def test_backup_check_observation_contract():
    schema = json.loads(Path("schemas/backup_check.json").read_text(encoding="utf-8"))
    check = {"schema": "backup-check/1", "vm": "db-01", "snapshot_id": "abc123",
             "baseline_sha256": "a" * 64, "detected_at": "2026-12-17T00:00:00Z",
             "status": "verified", "expected_files": 3, "matched_files": 3,
             "missing_files": 0, "changed_files": 0, "extra_files": 0}
    jsonschema.validate(check, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**check, "schema": "backup-event/1"}, schema)
    jsonschema.validate({**check, "status": "verification-error", "baseline_sha256": None}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**check, "status": "verified", "baseline_sha256": None}, schema)
