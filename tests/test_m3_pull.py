import json
import subprocess
import threading
from pathlib import Path

import jsonschema
import pytest

from lib.wire import read_jsonl
from services.evaluator import Evaluator
from services.evaluator.pull import parse_listing, poll, poll_all
from services.poller_fwjournald import deny_rows


def test_listing_handles_arbitrary_names_and_incomplete_input():
    assert parse_listing(b"a\n b\x001.5\x002\x00") == {"a\n b": (b"1.5", 2)}
    for broken in [b"x", b"x\x001\x00", b"x\x001\x002", b"x\x00bad\x002\x00"]:
        with pytest.raises(ValueError):
            parse_listing(broken)


def test_poll_failure_is_not_mass_deletion(monkeypatch):
    ev = Evaluator("app-01", "/srv/pubfiles")
    baseline = {str(i): (b"1", 0) for i in range(250)}
    ev.observe(baseline, 0)

    def timeout(args, **kwargs):
        assert "BatchMode=yes" in args and "StrictHostKeyChecking=yes" in args
        assert kwargs["timeout"] < 30
        raise subprocess.TimeoutExpired(args, 10)

    monkeypatch.setattr(subprocess, "check_output", timeout)
    alert = poll(ev)
    assert alert["type"] == "sensor-offline"
    assert alert["action"] == "abort+quarantine"
    assert ev.previous == baseline
    jsonschema.validate(alert, json.loads(Path("schemas/alert_record.json").read_bytes()))


def test_db_listing_uses_dedicated_ssh_alias_and_detects_its_own_changes(monkeypatch):
    ev = Evaluator("db-01", "/srv/dbdumps")
    ev.observe({}, 0)
    data = b"".join(f"dump-{i}\x001\x001\x00".encode() for i in range(201))

    def listing(args, **kwargs):
        assert args[-2:] == ["rrb-db-listing", "listing"]
        assert kwargs["timeout"] == 15
        return data

    monkeypatch.setattr(subprocess, "check_output", listing)
    alert = poll(ev)
    assert alert["vm"] == "db-01" and alert["watched_tree"] == "/srv/dbdumps"
    assert alert["file_count"] == 201 and alert["action"] == "abort+quarantine"
    jsonschema.validate(alert, json.loads(Path("schemas/alert_record.json").read_bytes()))


def test_poll_both_trees_independently_when_db_fails(monkeypatch):
    app = Evaluator("app-01", "/srv/pubfiles")
    db = Evaluator("db-01", "/srv/dbdumps")
    app.observe({"a": (b"1", 1)}, 0)
    db.observe({"b": (b"1", 1)}, 0)

    def listing(args, **kwargs):
        if args[-2] == "rrb-db-listing":
            raise subprocess.TimeoutExpired(args, 15)
        return b"a\x002\x001\x00"

    monkeypatch.setattr(subprocess, "check_output", listing)
    alerts = poll_all([app, db])
    assert alerts[0] is None
    assert alerts[1]["vm"] == "db-01" and alerts[1]["type"] == "sensor-offline"
    assert app.change_rate["file_count"] == 1 and db.change_rate is None


def test_polling_trees_runs_concurrently(monkeypatch):
    from services.evaluator import pull

    barrier = threading.Barrier(2, timeout=2)

    def fake_poll(ev):
        barrier.wait()
        return ev.vm

    monkeypatch.setattr(pull, "poll", fake_poll)
    assert poll_all([Evaluator("app-01", "/srv/pubfiles"),
                     Evaluator("db-01", "/srv/dbdumps")]) == ["app-01", "db-01"]


def test_firewall_only_maps_matching_kernel_records():
    message = "fw PROD->BKUP DENY IN=eth0 SRC=10.11.10.5 DST=10.12.30.5 PROTO=TCP DPT=22 SYN"
    entry = dict(MESSAGE=message, _TRANSPORT="kernel", __CURSOR="s=1")
    rows = list(deny_rows([dict(entry, MESSAGE="other"), dict(entry, _TRANSPORT="stdout"), entry]))
    row, = rows
    assert row["src"] == "10.11.10.5"
    assert row["dst"] == "10.12.30.5:22"
    assert row["detail"] == "s=1"
    assert row["source"] == "fw" and row["card"] == "S4"
    jsonschema.validate(row, json.loads(Path("schemas/deny.json").read_bytes()))


def test_firewall_repeat_pull(tmp_path, monkeypatch):
    from services.poller_fwjournald.__main__ import pull

    def export(args, **kwargs):
        assert args[-2:] == ["rrb-fw-journal", "journal"]
        assert "StrictHostKeyChecking=yes" in args
        return (b'{"_TRANSPORT":"kernel","__CURSOR":"a","MESSAGE":"fw PROD->BKUP DENY '
                b'SRC=10.11.10.5 DST=10.12.30.5 PROTO=ICMP"}\n')

    monkeypatch.setattr(subprocess, "check_output", export)
    output = tmp_path / "fw.jsonl"
    pull(output)
    pull(output)
    assert len(read_jsonl(output)) == 1
