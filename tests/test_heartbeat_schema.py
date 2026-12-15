import json
from pathlib import Path

import jsonschema
import pytest

from lib.wire import append_jsonl, read_jsonl


def test_heartbeat_contract(tmp_path):
    schema = json.loads(Path("schemas/heartbeat.json").read_text(encoding="utf-8"))
    path = tmp_path / "hb.jsonl"
    hb = dict(schema="hb/1", vm="app-01", ts="2026-12-15T00:00:00Z", seq=1, state="ok")
    append_jsonl(path, hb)
    record, = read_jsonl(path)
    jsonschema.validate(record, schema)
    for invalid in [dict(record, state="unknown"), dict(record, seq="1"), dict(record, extra=True)]:
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(invalid, schema)
