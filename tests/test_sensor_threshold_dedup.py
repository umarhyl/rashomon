import json
from pathlib import Path

import jsonschema

from lib.policy_render import render
from services.evaluator import Evaluator
from tools.touch_spammer import simulate


def test_p5_alert():
    alert, = simulate(300, 30)
    schema = json.loads(Path("schemas/alert_record.json").read_text(encoding="utf-8"))
    jsonschema.validate(alert, schema)
    assert alert["file_count"] == alert["event_count"] == 300
    assert alert["policy_text"] == render("P-5a", "mass-change")
    assert alert["action"] == "abort+quarantine"
    assert alert["window_s"] == 600


def test_spread_changes_fire_on_first_poll_above_threshold():
    alert, = simulate(300, 600)
    assert alert["file_count"] == 210
    assert alert["detected_at"] == "1970-01-01T00:07:00Z"


def test_baseline_deletion_threshold_and_cooldown():
    ev = Evaluator("app-01", "/srv/pubfiles")
    files = {str(i): 1 for i in range(300)}
    assert ev.observe(files, 0) is None
    for i in range(200):
        del files[str(i)]
    assert ev.observe(files, 30) is None
    files["200"] = 2
    alert = ev.observe(files, 60)
    assert alert["file_count"] == 201
    assert alert["detected_at"] == "1970-01-01T00:01:00Z"
    assert alert["cooldown_until"] == "1970-01-01T00:11:00Z"
    files.update({str(i): 3 for i in range(300)})
    assert ev.observe(files, 90) is None
    assert ev.observe(files, 660)["file_count"] == 300


def test_distinct_paths_and_expiry():
    ev = Evaluator("app-01", "/srv/pubfiles")
    for i in range(1001):
        assert ev.observe({"one": i}, i / 10) is None
    files = {str(i): 1 for i in range(200)}
    files["one"] = 1000
    assert ev.observe(files, 700) is None
    files["one"] += 1
    assert ev.observe(files, 701)["event_count"] == 201
