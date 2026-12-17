"""M4 dashboard puller (P-7). Single writer of /var/lib/rrb.

Responsibilities:
- ingest local mgmt-01 M3 spools (/var/lib/rrb-m3) into the dashboard tree:
    alerts.jsonl                 -> /var/lib/rrb/alerts/alerts.jsonl
    change-rate.jsonl            -> /var/lib/rrb/change-rate/change-rate.jsonl
    fw.jsonl + azure.jsonl       -> /var/lib/rrb/deny/deny.jsonl
- pull snapshots from bkup-01 and the restore/1 stream from restore-01 over
  SFTP (the only network component in the dashboard stack).
- validate every record against schemas/*.json, deduplicate repeated reads,
  skip partial trailing lines, and publish atomically (tmp + rename).
- never read or write backup credentials or repo passwords.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import jsonschema

from lib.wire import atomic_publish

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
CHANGE_RATE_LIMIT = 120
CHANGE_RATE_READ_BYTES = 1024 * 1024

SNAP_HOST = "bkup-01"
SNAP_REMOTE_DIR = "/snapshots"
SNAPSHOT_CANDIDATES = {
    "app-01": ("snap-app-01.json", "snap-prod-01.json"),
    "db-01": ("snap-db-01.json",),
}
RESTORE_HOST = "restore-01"
RESTORE_REMOTE = "/restore/restore-latest.jsonl"

HOST_ALIASES = {
    "bkup-01": "rrb-bkup-pull",
    "restore-01": "rrb-restore-pull",
}


@lru_cache(maxsize=None)
def _validator(schema_name: str) -> jsonschema.protocols.Validator:
    schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker() if schema_name == "change_rate.json" else None
    )


def valid_record(record, schema_name: str) -> bool:
    if not isinstance(record, dict) or not _validator(schema_name).is_valid(record):
        return False
    if schema_name == "change_rate.json":
        ts = record["ts"]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", ts):
            return False
        try:
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return False
    return True


def _canonical(record: dict) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _parse_jsonl_bytes(data: bytes) -> list[dict]:
    """Parse complete JSONL lines; ignore a partial trailing line and invalid rows."""
    records: list[dict] = []
    parts = data.split(b"\n")
    if data and not data.endswith(b"\n"):
        parts = parts[:-1]
    for raw in parts:
        if not raw.strip():
            continue
        try:
            record = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def _read_jsonl_path(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return _parse_jsonl_bytes(path.read_bytes())


def _write_jsonl_atomic(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(
        json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
        for record in records
    )
    atomic_publish(str(path), data)


def _merge_jsonl(source_records: list[dict], dest_path: Path, schema_name: str,
                 sort_key=None, limit=None) -> None:
    existing = [r for r in _read_jsonl_path(dest_path) if valid_record(r, schema_name)]
    seen = {_canonical(r) for r in existing}
    merged = list(existing)
    for record in source_records:
        if not valid_record(record, schema_name):
            continue
        key = _canonical(record)
        if key in seen:
            continue
        seen.add(key)
        merged.append(record)
    if sort_key is not None:
        merged.sort(key=sort_key)
    if limit is not None:
        merged = merged[-limit:]
    if merged != existing:
        _write_jsonl_atomic(dest_path, merged)


def _read_tail(path: Path) -> bytes:
    with path.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(max(0, size - CHANGE_RATE_READ_BYTES))
        if size > CHANGE_RATE_READ_BYTES:
            stream.readline()  # Discard the partial first line.
        return stream.read()


def ingest_local(m3_dir, dest_root) -> None:
    m3 = Path(m3_dir)
    dest = Path(dest_root)

    alerts_src = m3 / "alerts.jsonl"
    if alerts_src.is_file():
        _merge_jsonl(
            _parse_jsonl_bytes(alerts_src.read_bytes()),
            dest / "alerts" / "alerts.jsonl",
            "alert_record.json",
        )

    backup_src = m3 / "backup-events.jsonl"
    if backup_src.is_file():
        (dest / "backup-events").mkdir(parents=True, exist_ok=True)
        _merge_jsonl(_parse_jsonl_bytes(backup_src.read_bytes()),
                     dest / "backup-events" / "backup-events.jsonl", "backup_event.json")

    change_rate_src = m3 / "change-rate.jsonl"
    if change_rate_src.is_file():
        _merge_jsonl(
            _parse_jsonl_bytes(_read_tail(change_rate_src)),
            dest / "change-rate" / "change-rate.jsonl",
            "change_rate.json",
            sort_key=lambda r: (datetime.fromisoformat(r["ts"].replace("Z", "+00:00")), _canonical(r)),
            limit=CHANGE_RATE_LIMIT,
        )

    deny_rows: list[dict] = []
    for name in ("fw.jsonl", "azure.jsonl"):
        source = m3 / name
        if source.is_file():
            deny_rows.extend(_parse_jsonl_bytes(source.read_bytes()))
    valid_deny = [r for r in deny_rows if valid_record(r, "deny.json")]
    if valid_deny:
        deduped: dict[str, dict] = {}
        for row in valid_deny:
            deduped.setdefault(_canonical(row), row)
        ordered = sorted(deduped.values(), key=lambda r: (r.get("ts", ""), _canonical(r)))
        _merge_jsonl(
            ordered,
            dest / "deny" / "deny.jsonl",
            "deny.json",
            sort_key=lambda r: (r.get("ts", ""), _canonical(r)),
        )


def pull_snapshots(source, dest_root) -> None:
    dest = Path(dest_root) / "snapshots"
    for vm, candidates in SNAPSHOT_CANDIDATES.items():
        data = None
        for name in candidates:
            payload = source.get(SNAP_HOST, f"{SNAP_REMOTE_DIR}/{name}")
            if payload is not None:
                data = payload
                break
        if data is None:
            continue
        try:
            record = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not valid_record(record, "snapshots.json"):
            continue
        dest.mkdir(parents=True, exist_ok=True)
        atomic_publish(
            str(dest / f"snap-{vm}.json"),
            json.dumps(record, indent=2, sort_keys=True) + "\n",
        )
    for vm, name in (("app-01", "prod-01"), ("db-01", "db-01")):
        payload = source.get(SNAP_HOST, f"{SNAP_REMOTE_DIR}/check-{name}.json")
        try:
            record = json.loads(payload.decode("utf-8"))
            if record.get("vm") != vm or not valid_record(record, "backup_check.json"):
                continue
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"check-{vm}.json"
        atomic_publish(str(path), json.dumps(record, sort_keys=True) + "\n")
        path.chmod(0o640)


def pull_restore(source, dest_root) -> None:
    payload = source.get(RESTORE_HOST, RESTORE_REMOTE)
    if payload is None:
        return
    valid = [
        record for record in _parse_jsonl_bytes(payload)
        if valid_record(record, "restore_events.json")
    ]
    if not valid:
        return
    _write_jsonl_atomic(
        Path(dest_root) / "restore" / "restore-latest.jsonl",
        valid,
    )


class SftpSource:
    """Read-only SFTP fetcher using the pinned mgmt-01 SSH config."""

    def __init__(self, ssh_config: str = "/etc/rrb/dash_ssh_config", timeout: int = 5):
        self.ssh_config = ssh_config
        self.timeout = timeout

    def get(self, host: str, remote_path: str) -> bytes | None:
        alias = HOST_ALIASES.get(host, host)
        with tempfile.TemporaryDirectory(prefix="rrb-pull-") as tmp:
            local = Path(tmp) / "payload"
            batch = f"get {remote_path} {local.as_posix()}\n"
            try:
                proc = subprocess.run(
                    [
                        "sftp", "-F", self.ssh_config,
                        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                        "-o", "IdentitiesOnly=yes", "-b", "-", alias,
                    ],
                    input=batch,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except (OSError, subprocess.SubprocessError):
                return None
            if proc.returncode != 0 or not local.is_file():
                return None
            return local.read_bytes()


def pull_once(m3_dir=None, dest_root=None, source=None) -> None:
    m3 = Path(m3_dir or os.environ.get("RRB_M3_DIR", "/var/lib/rrb-m3"))
    dest = Path(dest_root or os.environ.get("RRB_DATA_ROOT", "/var/lib/rrb"))
    ingest_local(m3, dest)
    if source is not None:
        pull_snapshots(source, dest)
        pull_restore(source, dest)


def main() -> int:
    source = SftpSource(
        ssh_config=os.environ.get("RRB_PULL_SSH_CONFIG", "/etc/rrb/dash_ssh_config")
    )
    pull_once(source=source)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
