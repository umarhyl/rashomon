"""Contract tests for snap/1 snapshots cache (M2).

Covers:
- golden-like sample validates against schemas/snapshots.json
- generations < 2 is rejected by schema
- producer (services.restic_wrapper.snapshots_cache) builds snap/1 from a fake
  restic --json output and writes atomically
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "snapshots.json").read_text())


def _validate_snap(obj: dict) -> list[str]:
    """Minimal structural validator (no jsonschema dep in test env)."""
    errs = []
    for k in SCHEMA["required"]:
        if k not in obj:
            errs.append(f"missing:{k}")
    if obj.get("schema") != "snap/1":
        errs.append("schema")
    if not isinstance(obj.get("ok"), bool):
        errs.append("ok")
    snaps = obj.get("snapshots")
    if not isinstance(snaps, list):
        errs.append("snapshots")
    else:
        for i, s in enumerate(snaps):
            for k in ("id", "time", "tag"):
                if k not in s:
                    errs.append(f"snap[{i}].{k}")
    gen = obj.get("generations")
    if not isinstance(gen, int):
        errs.append("generations:type")
    elif gen < 2:
        errs.append("generations:min")
    allowed = set(SCHEMA["properties"].keys())
    extra = set(obj.keys()) - allowed
    if extra:
        errs.append(f"extra:{sorted(extra)}")
    return errs


def test_golden_snap_validates():
    sample = {
        "schema": "snap/1",
        "ok": True,
        "error": None,
        "vm": "app-01",
        "snapshots": [
            {"id": "aaaa1111", "time": "2026-12-14T00:00:00Z", "tag": "scheduled", "paths": ["/mnt/pull/app-01"]},
            {"id": "bbbb2222", "time": "2026-12-14T01:00:00Z", "tag": "scheduled", "paths": ["/mnt/pull/app-01"]},
        ],
        "generations": 2,
    }
    assert _validate_snap(sample) == []


def test_generations_one_is_rejected():
    sample = {
        "schema": "snap/1",
        "ok": False,
        "error": "only 1 generation",
        "vm": "app-01",
        "snapshots": [
            {"id": "aaaa1111", "time": "2026-12-14T00:00:00Z", "tag": "scheduled", "paths": ["/mnt/pull/app-01"]},
        ],
        "generations": 1,
    }
    errs = _validate_snap(sample)
    assert "generations:min" in errs


def test_producer_writes_snap1_from_fake_restic():
    # RED until services/restic_wrapper/snapshots_cache.py exists
    from services.restic_wrapper.snapshots_cache import build_snapshot_cache

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        fake = td / "restic"
        fake.write_text(
            "#!/bin/sh\n"
            "case \" $* \" in *' ls '*) printf '%s\\n' '{\"struct_type\":\"snapshot\"}' '{\"struct_type\":\"node\",\"type\":\"file\"}'; exit 0;; esac\n"
            "cat <<'JSON'\n"
            '[{"id":"aaaa1111","time":"2026-12-14T00:00:00Z","tags":["scheduled"],"paths":["/mnt/pull/app-01"]},'
            ' {"id":"bbbb2222","time":"2026-12-14T01:00:00Z","tags":["scheduled"],"paths":["/mnt/pull/app-01"]}]\n'
            "JSON\n"
        )
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)

        repo = td / "repo"
        repo.mkdir()
        pwd = td / "pwd"
        pwd.write_text("fake-password\n")
        out = td / "snap-app-01.json"

        rc = build_snapshot_cache(
            restic_bin=str(fake),
            repo=str(repo),
            password_file=str(pwd),
            vm="app-01",
            out_path=str(out),
        )
        assert rc == 0
        assert out.exists()
        obj = json.loads(out.read_text())
        assert _validate_snap(obj) == []
        assert obj["ok"] is True
        assert obj["generations"] == 2
        assert obj["vm"] == "app-01"
        assert len(obj["snapshots"]) == 2
        assert obj["snapshots"][0]["id"] == "aaaa1111"


def test_producer_uses_no_lock_so_readonly_repo_works():
    """Cache publisher must never require write access to the repo.

    restic takes a lock for `snapshots` by default; on bkup-01 the unit mounts
    /srv/restic read-only (ProtectSystem=strict + ReadOnlyPaths), so the
    producer must pass --no-lock (M2, P-5c read-only cache).
    """
    from services.restic_wrapper.snapshots_cache import build_snapshot_cache

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        args_file = td / "args.txt"
        fake = td / "restic"
        fake.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$@" > {args_file}\n'
            "case \" $* \" in *' ls '*) printf '%s\\n' '{\"struct_type\":\"snapshot\"}' '{\"struct_type\":\"node\",\"type\":\"file\"}'; exit 0;; esac\n"
            "cat <<'JSON'\n"
            '[{"id":"aaaa1111","time":"2026-12-14T00:00:00Z","tags":["scheduled"]},'
            ' {"id":"bbbb2222","time":"2026-12-14T01:00:00Z","tags":["scheduled"]}]\n'
            "JSON\n"
        )
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)

        repo = td / "repo"
        repo.mkdir()
        pwd = td / "pwd"
        pwd.write_text("fake-password\n")
        out = td / "snap-app-01.json"

        rc = build_snapshot_cache(
            restic_bin=str(fake),
            repo=str(repo),
            password_file=str(pwd),
            vm="app-01",
            out_path=str(out),
        )
        assert rc == 0
        args = args_file.read_text().splitlines()
        assert "--no-lock" in args
