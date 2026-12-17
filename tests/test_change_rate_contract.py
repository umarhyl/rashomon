"""change-rate/1 contract tests (P-5a, M3 producer -> M4 consumer)."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


def _schema() -> dict:
    return json.loads((ROOT / "schemas" / "change_rate.json").read_text(encoding="utf-8"))


def _samples() -> list[dict]:
    path = FIX / "change-rate" / "change-rate.jsonl"
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_schema_matches_m3_change_rate_1_contract():
    schema = _schema()
    assert schema["$id"] == "rrb/schemas/change_rate.json"
    assert schema["title"] == "change-rate/1"
    assert set(schema["required"]) == {
        "schema", "vm", "watched_tree", "ts", "window_s", "file_count",
    }
    props = schema["properties"]
    assert props["schema"] == {"const": "change-rate/1"}
    assert props["window_s"] == {"const": 600}
    assert props["file_count"] == {"type": "integer", "minimum": 0}
    assert schema["additionalProperties"] is False


def test_all_fixture_samples_validate_against_change_rate_schema():
    schema = _schema()
    samples = _samples()
    assert samples
    for sample in samples:
        jsonschema.validate(sample, schema, format_checker=jsonschema.FormatChecker())


@pytest.mark.parametrize(
    "mutation",
    [
        {"schema": "change-rate/2"},
        {"window_s": 30},
        {"file_count": -1},
        {"file_count": "many"},
        {"observed_s": 601},
        {"observed_s": -1},
        {"vm": ""},
        {"extra": True},
    ],
)
def test_schema_rejects_bad_change_rate_samples(mutation):
    sample = {**_samples()[0], **mutation}
    schema = _schema()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(sample, schema)
