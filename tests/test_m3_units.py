from configparser import ConfigParser
from pathlib import Path

import pytest


def load(name):
    unit = ConfigParser(interpolation=None)
    unit.read(Path("services/units") / name)
    return unit


@pytest.mark.parametrize("name,module,filename", [
    ("evaluator", "evaluator.pull", "alerts.jsonl"),
    ("poller-fwjournald", "poller_fwjournald", "fw.jsonl"),
    ("poller-azactivity", "poller_azactivity", "azure.jsonl"),
])
def test_m3_units(name, module, filename):
    service = load(name + ".service")["Service"]
    assert service["User"] == "rrb-m3"
    assert service["NoNewPrivileges"] == "yes"
    assert service["StateDirectory"] == "rrb-m3"
    assert service["WorkingDirectory"] == "/opt/rashomon"
    assert service["ExecStart"] == f"/usr/bin/python3 -m services.{module} /var/lib/rrb-m3/{filename}"
    if name == "evaluator":
        assert service["Restart"] == "on-failure"
    else:
        assert service["Type"] == "oneshot"
        timer = load(name + ".timer")
        assert timer["Timer"]["OnUnitActiveSec"] == "30s"
        assert timer["Install"]["WantedBy"] == "timers.target"


def test_evaluator_service_refuses_placeholder_policy(tmp_path, monkeypatch):
    from services.evaluator import pull

    monkeypatch.setattr(pull, "render", lambda *_: "PENDING D0")
    monkeypatch.setattr(pull, "poll", lambda *_: pytest.fail("polled before policy check"))
    with pytest.raises(RuntimeError, match="policy"):
        pull.run(tmp_path / "alerts.jsonl")


def test_evaluator_service_spools_one_alert_per_outage(tmp_path, monkeypatch):
    from lib.wire import read_jsonl
    from services.evaluator import pull

    path = tmp_path / "alerts.jsonl"
    alert = {"type": "sensor-offline"}
    events = iter([alert, alert, None, alert])
    monkeypatch.setattr(pull, "render", lambda *_: "fixture")
    monkeypatch.setattr(pull, "poll", lambda *_: next(events))
    monkeypatch.setattr(pull.time, "sleep", lambda _: None)
    with pytest.raises(StopIteration):
        pull.run(path)
    assert read_jsonl(path) == [alert, alert]
