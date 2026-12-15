import json
import subprocess
from pathlib import Path

import jsonschema
import pytest

from lib.wire import read_jsonl
from services.evaluator import Evaluator
from services.evaluator.pull import parse_listing, poll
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
