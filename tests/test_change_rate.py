import json
import subprocess
from pathlib import Path

import jsonschema
import pytest

from services.evaluator import Evaluator
from services.evaluator.pull import poll


def test_change_rate_matches_distinct_paths_and_expires_during_cooldown():
    ev = Evaluator("app-01", "/srv/pubfiles")
    schema = json.loads(Path("schemas/change_rate.json").read_text())
    ev.observe({"a": 0}, 0)
    assert ev.change_rate is None  # One listing cannot establish a change rate.
    ev.observe({"a": 1}, 30)
    ev.observe({"a": 2, "b": 1}, 60)
    record = ev.change_rate
    jsonschema.validate(record, schema, format_checker=jsonschema.FormatChecker())
    assert record == {"schema": "change-rate/1", "vm": "app-01",
                      "watched_tree": "/srv/pubfiles", "ts": "1970-01-01T00:01:00Z",
                      "window_s": 600, "file_count": 2, "observed_s": 60}
    ev.cooldown_until = 1000
    for now in range(90, 661, 30):
        ev.observe({"a": 2, "b": 1}, now)
    assert ev.change_rate["file_count"] == 0
    assert ev.change_rate["observed_s"] == 600


def test_poll_failure_does_not_publish_a_stale_sample(monkeypatch):
    ev = Evaluator("app-01", "/srv/pubfiles")
    ev.observe({"a": 0}, 0)
    ev.observe({"a": 1}, 30)

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired(args, 10)

    monkeypatch.setattr(subprocess, "check_output", fail)
    assert poll(ev)["type"] == "sensor-offline"
    assert ev.change_rate is None
    ev.observe({"a": 1}, 100)
    assert ev.change_rate["observed_s"] == 0


def test_sample_agrees_with_mass_change_alert():
    ev = Evaluator("app-01", "/srv/pubfiles")
    ev.observe({}, 0)
    alert = ev.observe({str(i): 1 for i in range(201)}, 30)
    assert alert["file_count"] == ev.change_rate["file_count"] == 201
    assert alert["window_s"] == ev.change_rate["window_s"] == 600


def test_coverage_restarts_after_a_long_gap():
    ev = Evaluator("app-01", "/srv/pubfiles")
    ev.observe({"a": 0}, 0)
    ev.observe({"a": 1}, 30)
    ev.observe({"a": 1}, 100)
    assert ev.change_rate["observed_s"] == 0


def test_service_writes_samples_after_successful_polls(tmp_path, monkeypatch):
    from services.evaluator import pull

    listings = {"rrb-app-listing": iter([b"a\x001\x001\x00", b"a\x002\x001\x00"]),
                "rrb-db-listing": iter([b"b\x001\x001\x00", b"b\x001\x001\x00"])}
    monkeypatch.setattr(subprocess, "check_output", lambda args, **kw: next(listings[args[-2]]))
    sleeps = iter([None])

    def sleep(_):
        try:
            next(sleeps)
        except StopIteration:
            raise KeyboardInterrupt

    monkeypatch.setattr(pull.time, "sleep", sleep)
    monkeypatch.setattr(pull, "publish", lambda *a: None)
    monkeypatch.setattr(pull, "deliver", lambda *a: None)
    output = tmp_path / "alerts.jsonl"
    with pytest.raises(KeyboardInterrupt):
        pull.run(output)
    records = [json.loads(line) for line in (tmp_path / "change-rate.jsonl").read_text().splitlines()]
    assert [(record["vm"], record["file_count"]) for record in records] == [("app-01", 1), ("db-01", 0)]


def test_sample_write_failure_does_not_stop_polling(tmp_path, monkeypatch, capsys):
    from services.evaluator import pull

    calls = []
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: calls.append(1) or b"a\x001\x001\x00")
    monkeypatch.setattr(pull, "append_jsonl", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    monkeypatch.setattr(pull, "publish", lambda *a: None)
    sleeps = iter([None, None])

    def sleep(_):
        try:
            next(sleeps)
        except StopIteration:
            raise KeyboardInterrupt

    monkeypatch.setattr(pull.time, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        pull.run(tmp_path / "alerts.jsonl")
    assert len(calls) == 6
    assert "change-rate publish failed" in capsys.readouterr().err
