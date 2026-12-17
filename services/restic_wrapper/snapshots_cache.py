"""Snapshots cache producer (M2, P-5c).

Runs `restic snapshots --json` for a repo and publishes a snap/1 JSON file
atomically (tmp + fsync + rename). The dashboard/puller reads this file.

Safety/contract notes:
- No repo passwords are ever written to the cache (only --password-file is used).
- No destructive restic subcommands are used.
- Schema (schemas/snapshots.json) requires generations >= 2. When the real
  count is < 2, we still publish an honest record with ok=false and the real
  generations count; schema validation will flag generations:min. This conflict
  is recorded in docs/m2_open_items.md (schema cannot be edited by M2).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _atomic_write_json(path: str, obj: Dict[str, Any]) -> None:
    """Atomic publish: write tmp, fsync, rename. (lib.wire.atomic_publish is a stub.)"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    data = json.dumps(obj, indent=2, sort_keys=True) + "\n"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
    # best-effort dir fsync
    try:
        dfd = os.open(str(p.parent), os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def _normalize_snapshot(s: Dict[str, Any]) -> Dict[str, Any]:
    # restic snapshots --json uses "short_id"/"id", "time", "tags", "paths"
    snap_id = s.get("short_id") or s.get("id") or ""
    tags = s.get("tags") or []
    tag = tags[0] if isinstance(tags, list) and tags else (s.get("tag") or "scheduled")
    out: Dict[str, Any] = {
        "id": str(snap_id),
        "time": str(s.get("time") or ""),
        "tag": str(tag),
    }
    paths = s.get("paths")
    if isinstance(paths, list):
        out["paths"] = [str(x) for x in paths]
    return out


def build_snapshot_cache(
    *,
    restic_bin: str,
    repo: str,
    password_file: str,
    vm: str,
    out_path: str,
    timeout: int = 60,
) -> int:
    """Build and publish a snap/1 cache file. Returns 0 on publish success."""
    error: Optional[str] = None
    snaps_out: List[Dict[str, Any]] = []
    try:
        cmd = [restic_bin, "-r", repo, "--password-file", password_file, "snapshots", "--json", "--no-lock"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            tail = (proc.stdout or proc.stderr or "").strip().splitlines()[-1] if (proc.stdout or proc.stderr) else ""
            error = f"restic snapshots failed rc={proc.returncode}: {tail[:300]}"
        else:
            raw = json.loads(proc.stdout or "[]")
            if not isinstance(raw, list):
                error = "restic snapshots output was not a JSON array"
            else:
                snaps_out = [_normalize_snapshot(s) for s in raw]
    except Exception as e:
        error = f"error: {type(e).__name__}: {e}"

    generations = len(snaps_out)
    if error is None and generations >= 2:
        try:
            latest = max(snaps_out, key=lambda s: datetime.fromisoformat(s["time"].replace("Z", "+00:00")).timestamp())
            if not latest["id"]:
                raise ValueError("missing snapshot ID")
            cmd = [restic_bin, "-r", repo, "--password-file", password_file, "ls",
                   "--json", "--no-lock", latest["id"]]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if proc.returncode != 0:
                raise ValueError("restic ls failed")
            rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            if not rows or not isinstance(rows[0], dict) or rows[0].get("struct_type") != "snapshot":
                raise ValueError("missing snapshot header")
            count = 0
            for row in rows[1:]:
                if not isinstance(row, dict) or row.get("struct_type") != "node" or row.get("type") not in {
                    "file", "dir", "symlink", "chardev", "blockdev", "fifo", "socket"
                }:
                    raise ValueError("invalid snapshot entry")
                count += row["type"] == "file"
            if count == 0:
                error = f"latest snapshot {latest['id']} is empty (0 files)"
        except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as e:
            error = f"snapshot content check failed: {type(e).__name__}"
    ok = error is None and generations >= 2
    if error is None and generations < 2:
        error = f"insufficient generations: {generations} (need >= 2 per P-5c)"

    obj: Dict[str, Any] = {
        "schema": "snap/1",
        "ok": ok,
        "error": error,
        "vm": vm,
        "snapshots": snaps_out,
        "generations": generations,
    }
    try:
        _atomic_write_json(out_path, obj)
    except Exception as e:
        # cannot publish; report on stderr only (no secrets)
        print(f"snapshots_cache: publish failed: {type(e).__name__}", file=sys.stderr)
        return 2
    return 0 if ok else 1


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Publish snap/1 cache from restic snapshots --json")
    ap.add_argument("--restic-bin", default=os.environ.get("RRB_RESTIC_BIN", "restic"))
    ap.add_argument("--repo", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--vm", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=60)
    args = ap.parse_args(argv)

    return build_snapshot_cache(
        restic_bin=args.restic_bin,
        repo=args.repo,
        password_file=args.password_file,
        vm=args.vm,
        out_path=args.out,
        timeout=args.timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
