"""Red stub — test_alert_record_schema: golden fixtures validate against the schema."""
import json
from pathlib import Path

FIX = Path("tests/fixtures")


def test_alert_fixtures_validate():
    schema = json.loads(Path("schemas/alert_record.json").read_text())
    assert schema["title"] == "alert/1"
    # TODO (M5, D0): golden fixture files in tests/fixtures/alerts/
    # for alert_type in [...] : jsonschema.validate(fixture, schema)
