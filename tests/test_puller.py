"""M4 dashboard puller tests.

The puller is the single writer of /var/lib/rrb. It validates every record
against the schemas, deduplicates repeated reads, ignores partial trailing
lines, and never publishes schema-invalid records.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import jsonschema

from lib.wire import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


class FakeSource:
    def __init__(self, files: dict[tuple[str, str], bytes]):
        self.files = files

    def get(self, host: str, path: str) -> bytes | None:
        return self.files.get((host, path))


def _schema(name: str) -> dict:
    return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))


def test_ingest_local_validates_dedupes_and_combines_deny(tmp_path):
    from dash.puller import ingest_local

    m3 = tmp_path / "rrb-m3"
    m3.mkdir()
    alerts_lines = [
        line for line in (FIX / "alerts" / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    payload = "\n".join(alerts_lines) + "\n" + alerts_lines[0] + "\n"
    payload += json.dumps({"schema": "alert/1", "type": "mass-change"}) + "\n"
    (m3 / "alerts.jsonl").write_text(payload, encoding="utf-8")
    with (m3 / "alerts.jsonl").open("ab") as stream:
        stream.write(b'{"schema":"alert/1","type":"mass-ch')

    deny_lines = [
        json.loads(line)
        for line in (FIX / "deny" / "deny.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fw = [row for row in deny_lines if row["source"] == "fw"]
    azure = [row for row in deny_lines if row["source"] != "fw"]
    (m3 / "fw.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in fw), encoding="utf-8"
    )
    (m3 / "azure.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in azure + azure[:1])
        + json.dumps({"schema": "deny/1", "source": "activity-log"}) + "\n",
        encoding="utf-8",
    )

    dest = tmp_path / "rrb"
    ingest_local(m3, dest)
    ingest_local(m3, dest)

    alerts = read_jsonl(dest / "alerts" / "alerts.jsonl")
    assert len(alerts) == len(alerts_lines)
    for record in alerts:
        jsonschema.validate(record, _schema("alert_record.json"))

    deny = read_jsonl(dest / "deny" / "deny.jsonl")
    assert len(deny) == len(deny_lines)
    for record in deny:
        jsonschema.validate(record, _schema("deny.json"))
    assert {row["source"] for row in deny} == {"fw", "activity-log"}


def test_ingest_local_tolerates_missing_sources(tmp_path):
    from dash.puller import ingest_local

    m3 = tmp_path / "empty-m3"
    m3.mkdir()
    dest = tmp_path / "rrb"
    ingest_local(m3, dest)
    assert not (dest / "alerts" / "alerts.jsonl").exists()
    assert not (dest / "deny" / "deny.jsonl").exists()


def test_pull_snapshots_maps_prod_repo_name_and_validates(tmp_path):
    from dash.puller import pull_snapshots

    files = {
        ("bkup-01", "/snapshots/snap-prod-01.json"):
            (FIX / "snapshots" / "snap-app-01.json").read_bytes(),
        ("bkup-01", "/snapshots/snap-db-01.json"):
            (FIX / "snapshots" / "snap-db-01.json").read_bytes(),
    }
    dest = tmp_path / "rrb"
    pull_snapshots(FakeSource(files), dest)
    pull_snapshots(FakeSource(files), dest)

    for vm in ("app-01", "db-01"):
        path = dest / "snapshots" / f"snap-{vm}.json"
        assert path.exists()
        record = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.validate(record, _schema("snapshots.json"))
        assert record["vm"] == vm


def test_pull_snapshots_skips_invalid_payload(tmp_path):
    from dash.puller import pull_snapshots

    files = {
        ("bkup-01", "/snapshots/snap-db-01.json"): b'{"schema":"snap/1"}',
    }
    dest = tmp_path / "rrb"
    pull_snapshots(FakeSource(files), dest)
    assert not (dest / "snapshots" / "snap-db-01.json").exists()


def test_pull_backup_check_validates_and_maps_repo_name(tmp_path):
    from dash.puller import pull_snapshots
    check = {"schema": "backup-check/1", "vm": "app-01", "snapshot_id": "abc",
             "baseline_sha256": "a" * 64, "detected_at": "2026-12-17T00:00:00Z",
             "status": "verified", "expected_files": 1, "matched_files": 1,
             "missing_files": 0, "changed_files": 0, "extra_files": 0}
    source = FakeSource({("bkup-01", "/snapshots/check-prod-01.json"): json.dumps(check).encode()})
    pull_snapshots(source, tmp_path)
    path = tmp_path / "snapshots/check-app-01.json"
    assert json.loads(path.read_text()) == check
    if os.name != "nt":
        assert path.stat().st_mode & 0o040


def test_pull_restore_stream_validates_records(tmp_path):
    from dash.puller import pull_restore

    raw = (FIX / "restore" / "restore-latest.jsonl").read_bytes()
    expected = [
        json.loads(line)
        for line in raw.decode(encoding="utf-8").splitlines()
        if line.strip()
    ]
    files = {
        ("restore-01", "/restore/restore-latest.jsonl"):
            raw + b'{"schema":"restore/1","step":"bogus","status":"ok","ts":"2026-12-14T10:00:00Z"}\n',
    }
    dest = tmp_path / "rrb"
    pull_restore(FakeSource(files), dest)
    events = read_jsonl(dest / "restore" / "restore-latest.jsonl")
    assert events == expected
    for event in events:
        jsonschema.validate(event, _schema("restore_events.json"))


def test_sftp_uses_portable_options(monkeypatch):
    from dash.puller import SftpSource
    from types import SimpleNamespace
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr('dash.puller.subprocess.run', run)
    assert SftpSource().get('bkup-01', '/snapshots/snap-prod-01.json') is None
    assert '-T' not in calls[0]
