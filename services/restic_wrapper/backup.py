"""Abort-gated restic backup wrapper (M2, P-1/P-2/P-5c).

Behavior (safe defaults):
- ABORT flag present => exit non-zero before doing any work.
- ABORT flag checked before every batch (covers pre-flight and between-batches).
- mountpoint -q fail-closed before each batch.
- restic invoked with --password-file (never password on argv).
- No destructive restic retention subcommands are ever invoked.
- On SIGTERM: terminate in-flight restic and exit non-zero.
- Emits one-line JSON log events.

A "batch" is one repo/mount pair. A mid-run abort between batches means the
next batch is not started, so snapshot count remains unchanged for that batch.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import load_config


class AbortRequested(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _log_event(log_path: str, event: Dict[str, Any]) -> None:
    event = {"ts": _utc_now(), **event}
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, separators=(",", ":"), sort_keys=True) + "\n"
    # append; fsync best-effort (small log)
    with open(p, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass


def abort_present(cfg: Dict[str, Any]) -> bool:
    """Return True if backup must abort.

    Default (strict=false): abort only when the flag file exists.
    strict=true: also abort when the flag path is unreadable as a safety
    measure (e.g. mount/bridge in bad state). This is configurable and logged.
    """
    flag = cfg["abort_flag"]
    try:
        return Path(flag).exists()
    except Exception:
        # unreadable path
        if cfg.get("abort_strict", False):
            return True
        return False


def _check_abort(cfg: Dict[str, Any], log_path: str, phase: str, batch: Optional[str] = None) -> None:
    if abort_present(cfg):
        _log_event(log_path, {"event": "abort", "phase": phase, "batch": batch, "rc": 3})
        raise AbortRequested(f"abort flag present at {cfg['abort_flag']}")


def _run_cmd(cmd: List[str], *, log_path: str, event: str, batch: str) -> int:
    """Run command, streaming no secrets, return rc. SIGTERM-safe."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def _handle_term(signum, frame):
        try:
            proc.terminate()
        except Exception:
            pass

    old_term = signal.getsignal(signal.SIGTERM)
    old_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, _handle_term)
    signal.signal(signal.SIGINT, _handle_term)
    try:
        out, _ = proc.communicate()
    finally:
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGINT, old_int)
    # keep log compact; do not include secrets (cmd has no secrets)
    tail = (out or "").strip().splitlines()[-1] if out else ""
    _log_event(log_path, {"event": event, "batch": batch, "rc": proc.returncode, "detail": tail[:500]})
    return proc.returncode


def _check_mount(cfg: Dict[str, Any], batch: Dict[str, Any], log_path: str) -> None:
    mount = batch["mount"]
    mountpoint_bin = cfg.get("mountpoint_bin", "mountpoint")
    cmd = [mountpoint_bin, "-q", mount]
    rc = _run_cmd(cmd, log_path=log_path, event="mount_check", batch=batch["name"])
    if rc != 0:
        _log_event(log_path, {"event": "fail_closed", "reason": "mount_not_ready", "batch": batch["name"], "mount": mount, "rc": 2})
        raise RuntimeError(f"mount not ready: {mount}")


def _run_restic_backup(cfg: Dict[str, Any], batch: Dict[str, Any], log_path: str) -> None:
    restic_bin = cfg.get("restic_bin", "restic")
    cmd = [
        restic_bin,
        "-r", batch["repo"],
        "--password-file", batch["password_file"],
        "backup",
        batch["mount"],
        "--tag", batch.get("tag", "scheduled"),
    ]
    rc = _run_cmd(cmd, log_path=log_path, event="restic_backup", batch=batch["name"])
    if rc != 0:
        raise RuntimeError(f"restic backup failed for {batch['name']} rc={rc}")


def run_backup(config_path: Optional[str] = None) -> int:
    """Run abort-gated backup for all configured batches.

    Returns 0 on success, non-zero on abort/failure.
    """
    cfg = load_config(config_path)
    log_path = cfg["log_path"]
    _log_event(log_path, {"event": "start", "batches": [b["name"] for b in cfg["batches"]]})

    try:
        _check_abort(cfg, log_path, phase="preflight")
    except AbortRequested as e:
        _log_event(log_path, {"event": "exit", "rc": 3, "reason": "aborted_preflight"})
        return 3

    for batch in cfg["batches"]:
        # check before each batch (preflight already done; this covers between-batches)
        try:
            _check_abort(cfg, log_path, phase="between_batches", batch=batch["name"])
        except AbortRequested:
            _log_event(log_path, {"event": "exit", "rc": 3, "reason": "aborted_between_batches", "batch": batch["name"]})
            return 3

        try:
            _check_mount(cfg, batch, log_path)
        except Exception as e:
            _log_event(log_path, {"event": "exit", "rc": 2, "reason": "mount_check_failed", "batch": batch["name"]})
            return 2

        # final check right before invoking restic (narrows race window)
        try:
            _check_abort(cfg, log_path, phase="before_invoke", batch=batch["name"])
        except AbortRequested:
            _log_event(log_path, {"event": "exit", "rc": 3, "reason": "aborted_before_invoke", "batch": batch["name"]})
            return 3

        try:
            _run_restic_backup(cfg, batch, log_path)
        except Exception:
            _log_event(log_path, {"event": "exit", "rc": 1, "reason": "backup_failed", "batch": batch["name"]})
            return 1

    _log_event(log_path, {"event": "exit", "rc": 0, "reason": "ok"})
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    config_path = None
    if len(argv) == 2 and argv[0] in ("--config", "-c"):
        config_path = argv[1]
    elif len(argv) == 1:
        config_path = argv[0]
    elif argv:
        print("usage: python -m services.restic_wrapper.backup [--config PATH]", file=sys.stderr)
        return 2
    return run_backup(config_path)


if __name__ == "__main__":
    raise SystemExit(main())
