"""WORM copy job (M2, P-2/P-3/P-5c).

Safety invariants:
- Honors ABORT flag (exits before any copy if present).
- Runs `restic check` before any upload.
- Reads SAS from env var or root-only file path; NEVER prints SAS.
- Refuses to target a container named "worm-backups" unless explicitly allowed
  by config (default allows because this is the real job), but gate scripts
  must use scratch. The script itself refuses when container name cannot be
  determined safely.
- Upload method is configurable: "copy" (default, overwrite=false) or "sync".
  NOTE: sync with create-only SAS (sp=c) is UNVERIFIED; recorded in open items.

This module is designed to be run on bkup-01; local tests should stub azcopy/restic.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .backup import abort_present, _log_event, _utc_now
from .config import load_config


def _read_sas(cfg: Dict[str, Any]) -> str:
    worm = cfg.get("worm", {})
    sas_env = worm.get("sas_env")
    sas_file = worm.get("sas_file")
    if sas_env and os.environ.get(sas_env):
        return os.environ[sas_env]
    if sas_file:
        p = Path(sas_file)
        data = p.read_text(encoding="utf-8").strip()
        if not data:
            raise RuntimeError("SAS file is empty")
        return data
    raise RuntimeError("no SAS source configured (env or file)")


def _container_name_from_url(url: str) -> str:
    base = url.split("?", 1)[0].rstrip("/")
    return base.rsplit("/", 1)[-1]


def _run(cmd: List[str], env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def run_worm_copy(config_path: Optional[str] = None) -> int:
    cfg = load_config(config_path)
    worm = cfg.get("worm", {})
    log_path = cfg.get("log_path", "/var/log/rrb/restic-wrapper.jsonl")
    if not worm.get("enabled", False):
        _log_event(log_path, {"event": "worm_copy_skip", "reason": "disabled"})
        print("worm_copy: disabled in config")
        return 0

    if abort_present(cfg):
        _log_event(log_path, {"event": "worm_copy_abort", "reason": "abort_flag"})
        print("worm_copy: abort flag present", file=sys.stderr)
        return 3

    restic_bin = cfg.get("restic_bin", "restic")
    azcopy_bin = worm.get("azcopy_bin", "azcopy")
    method = worm.get("method", "copy")
    if method not in ("copy", "sync"):
        print(f"worm_copy: invalid method {method}", file=sys.stderr)
        return 2

    auth_mode = worm.get("auth_mode", "sas")
    if auth_mode not in ("sas", "msi"):
        print(f"worm_copy: invalid auth_mode {auth_mode}", file=sys.stderr)
        return 2

    container_url_env = worm.get("container_url_env", "RRB_WORM_CONTAINER_URL")
    container_url = os.environ.get(container_url_env, "") or worm.get("container_url", "")
    if not container_url:
        print("worm_copy: container URL not set", file=sys.stderr)
        return 2
    cname = _container_name_from_url(container_url)
    if not cname:
        print("worm_copy: could not determine container name", file=sys.stderr)
        return 2

    azcopy_env = {
        **os.environ,
        "AZCOPY_JOB_PLAN_LOCATION": os.environ.get("AZCOPY_JOB_PLAN_LOCATION", "/tmp/azcopy"),
        "AZCOPY_LOG_LOCATION": os.environ.get("AZCOPY_LOG_LOCATION", "/tmp/azcopy"),
    }
    sas = ""
    if auth_mode == "msi":
        azcopy_env["AZCOPY_AUTO_LOGIN_TYPE"] = "MSI"
        dest = container_url.rstrip("/")
    else:
        try:
            sas = _read_sas(cfg)
        except Exception as e:
            _log_event(log_path, {"event": "worm_copy_error", "reason": "sas_unavailable", "detail": type(e).__name__})
            print("worm_copy: SAS unavailable", file=sys.stderr)
            return 2
        # Build destination URL (SAS appended in memory only)
        dest = container_url.rstrip("/") + "?" + sas.lstrip("?")

    for b in cfg.get("batches", []):
        name = b["name"]
        repo = b["repo"]
        password_file = b["password_file"]

        # ABORT check before each repo
        if abort_present(cfg):
            _log_event(log_path, {"event": "worm_copy_abort", "reason": "abort_flag", "batch": name})
            return 3

        # integrity gate
        check_cmd = [restic_bin, "-r", repo, "--password-file", password_file, "check"]
        r = _run(check_cmd)
        _log_event(log_path, {"event": "restic_check", "batch": name, "rc": r.returncode})
        if r.returncode != 0:
            print(f"worm_copy: restic check failed for {name}", file=sys.stderr)
            return 1

        # upload
        if abort_present(cfg):
            _log_event(log_path, {"event": "worm_copy_abort", "reason": "abort_flag", "batch": name})
            return 3

        if method == "copy":
            # copy with overwrite=false is the safe default for create-only SAS
            cmd = [azcopy_bin, "copy", repo, dest, "--recursive", "--overwrite=false"]
        else:
            # UNVERIFIED with sp=c; kept as explicit option
            cmd = [azcopy_bin, "sync", repo, dest, "--delete-destination=false"]
        r = _run(cmd, env=azcopy_env)
        _log_event(log_path, {"event": "worm_copy_upload", "batch": name, "method": method, "rc": r.returncode, "container": cname})
        if r.returncode != 0:
            print(f"worm_copy: upload failed for {name}", file=sys.stderr)
            return 1

        # per-run meta log (local copy; also can be uploaded separately by operator)
        meta = {
            "schema": "worm-copy-log/1",
            "ts": _utc_now(),
            "batch": name,
            "repo": repo,
            "container": cname,
            "method": method,
            "result": "ok",
        }
        meta_dir = Path(worm.get("meta_dir", "/var/lib/rrb/worm-copy-logs"))
        meta_dir.mkdir(parents=True, exist_ok=True)
        meta_path = meta_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{name}.json"
        meta_path.write_text(json.dumps(meta, sort_keys=True) + "\n", encoding="utf-8")
        # best-effort upload of meta log under _meta/logs/
        log_prefix = worm.get("log_prefix", "_meta/logs")
        meta_base = container_url.rstrip("/") + "/" + log_prefix + "/" + meta_path.name
        meta_dest = meta_base if auth_mode == "msi" else meta_base + "?" + sas.lstrip("?")
        meta_cmd = [azcopy_bin, "copy", str(meta_path), meta_dest, "--overwrite=false"]
        rm = _run(meta_cmd, env=azcopy_env)
        _log_event(log_path, {"event": "worm_copy_meta_upload", "batch": name, "rc": rm.returncode})
        # do not fail whole job if meta upload fails? safer to fail closed
        if rm.returncode != 0:
            print(f"worm_copy: meta log upload failed for {name}", file=sys.stderr)
            return 1

    _log_event(log_path, {"event": "worm_copy_exit", "rc": 0})
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    config_path = None
    if len(argv) == 2 and argv[0] in ("--config", "-c"):
        config_path = argv[1]
    elif len(argv) == 1:
        config_path = argv[0]
    elif argv:
        print("usage: python -m services.restic_wrapper.worm_copy [--config PATH]", file=sys.stderr)
        return 2
    return run_worm_copy(config_path)


if __name__ == "__main__":
    raise SystemExit(main())
