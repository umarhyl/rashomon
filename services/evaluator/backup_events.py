"""Publish snapshot verification events on the management evaluator."""
import json
from pathlib import Path

from lib.wire import append_jsonl, read_jsonl


def _key(record):
    return tuple(record.get(k) for k in ("vm", "snapshot_id", "baseline_sha256", "status",
                                         "expected_files", "matched_files", "missing_files",
                                         "changed_files", "extra_files"))


def publish_checks(directory, output):
    import jsonschema

    schema = json.loads((Path(__file__).resolve().parents[2] / "schemas/backup_check.json").read_text(encoding="utf-8"))
    output = Path(output)
    seen = {_key(row) for row in read_jsonl(output)} if output.exists() else set()
    for path in sorted(Path(directory).glob("check-*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            jsonschema.validate(row, schema)
            if row["status"] != "verification-error":
                if row["expected_files"] != row["matched_files"] + row["missing_files"] + row["changed_files"]:
                    continue
                mismatch = row["missing_files"] + row["changed_files"] + row["extra_files"]
                if (row["status"] == "verified") != (mismatch == 0 and row["expected_files"] > 0):
                    continue
            if _key(row) not in seen:
                append_jsonl(output, {**row, "schema": "backup-event/1"})
                seen.add(_key(row))
        except (OSError, ValueError, TypeError, jsonschema.ValidationError):
            continue
