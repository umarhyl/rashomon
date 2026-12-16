"""Coverage guard: every alert_policy entry type has a golden fixture.

Pins the fixture set to the frozen alert_policy.txt entry set so the
golden coverage cannot silently shrink (review finding: previous tests
passed with only 5 of 7 types covered)."""
from pathlib import Path

ALERT_POLICY = Path("policies/alert_policy.txt")
FIXTURES = Path("tests/fixtures/alerts")


def test_all_alert_policy_types_have_fixtures():
    expected = set()
    for raw in ALERT_POLICY.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        ref, kind, _ = line.split("|", 2)
        expected.add(kind)

    fixtures = {p.stem for p in FIXTURES.glob("*.json")}
    assert fixtures == expected, (
        f"fixture/policy type mismatch: missing={sorted(expected - fixtures)}, "
        f"extra={sorted(fixtures - expected)}"
    )


def test_alerts_jsonl_covers_all_types():
    expected = set()
    for raw in ALERT_POLICY.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        _, kind, _ = line.split("|", 2)
        expected.add(kind)

    import json

    seen = set()
    for raw in (FIXTURES / "alerts.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            seen.add(json.loads(raw)["type"])
    assert seen == expected, (
        f"alerts.jsonl/policy type mismatch: missing={sorted(expected - seen)}, "
        f"extra={sorted(seen - expected)}"
    )
