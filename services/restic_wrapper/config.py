"""Configuration loader for the restic wrapper.

All hostnames, paths, repo names, and mount points come from a single JSON
config file. Environment variables can override selected fields so operators
do not hardcode deployment-specific values into code.

No secrets are read here except paths to secret files.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List


DEFAULTS: Dict[str, Any] = {
    "abort_flag": "/srv/agent/ABORT",
    # strict=false (safe default): only an actually-present flag aborts.
    # strict=true: an unreadable flag path (e.g. broken mount) also aborts.
    "abort_strict": False,
    "restic_bin": "restic",
    "mountpoint_bin": "mountpoint",
    "log_path": "/var/log/rrb/restic-wrapper.jsonl",
    # Batch = one repo/mount pair. Checked in order.
    "batches": [
        {
            "name": "prod-01",
            "repo": "/srv/restic/prod-01",
            "mount": "/mnt/pull/app-01",
            "password_file": "/etc/restic/prod-01.pwd",
            "tag": "scheduled",
        },
        {
            "name": "db-01",
            "repo": "/srv/restic/db-01",
            "mount": "/mnt/pull/db-01",
            "password_file": "/etc/restic/db-01.pwd",
            "tag": "scheduled",
        },
    ],
    # worm copy settings (used by worm-copy script; kept here as single config)
    "worm": {
        "enabled": False,
        "method": "copy",  # "copy" (overwrite=false) or "sync" (UNVERIFIED with sp=c)
        "azcopy_bin": "azcopy",
        "container_url_env": "RRB_WORM_CONTAINER_URL",  # URL from env
        "sas_env": "RRB_WORM_SAS",  # SAS from env (never printed)
        "sas_file": "",  # alternative: root-only file path
        "log_prefix": "_meta/logs",
        "scratch_container_name": "scratch",
        "real_container_name": "worm-backups",
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | None = None) -> Dict[str, Any]:
    """Load config JSON then apply env overrides.

    Env overrides (all optional):
      RRB_CONFIG                 - path to config JSON
      RRB_ABORT_FLAG             - abort flag path
      RRB_ABORT_STRICT           - "1"/"true" to enable strict abort
      RRB_RESTIC_BIN             - restic binary
      RRB_MOUNTPOINT_BIN         - mountpoint binary
      RRB_LOG_PATH               - JSONL log path
      RRB_BATCHES_JSON           - JSON array of batch objects (full override)
    """
    cfg_path = path or os.environ.get("RRB_CONFIG")
    cfg: Dict[str, Any] = dict(DEFAULTS)
    if cfg_path:
        data = json.loads(Path(cfg_path).read_text())
        if not isinstance(data, dict):
            raise ValueError("config must be a JSON object")
        cfg = _deep_merge(cfg, data)

    # env overrides
    if os.environ.get("RRB_ABORT_FLAG"):
        cfg["abort_flag"] = os.environ["RRB_ABORT_FLAG"]
    if os.environ.get("RRB_ABORT_STRICT"):
        cfg["abort_strict"] = os.environ["RRB_ABORT_STRICT"].lower() in ("1", "true", "yes")
    if os.environ.get("RRB_RESTIC_BIN"):
        cfg["restic_bin"] = os.environ["RRB_RESTIC_BIN"]
    if os.environ.get("RRB_MOUNTPOINT_BIN"):
        cfg["mountpoint_bin"] = os.environ["RRB_MOUNTPOINT_BIN"]
    if os.environ.get("RRB_LOG_PATH"):
        cfg["log_path"] = os.environ["RRB_LOG_PATH"]
    if os.environ.get("RRB_BATCHES_JSON"):
        batches = json.loads(os.environ["RRB_BATCHES_JSON"])
        if not isinstance(batches, list):
            raise ValueError("RRB_BATCHES_JSON must be a JSON array")
        cfg["batches"] = batches

    _validate(cfg)
    return cfg


def _validate(cfg: Dict[str, Any]) -> None:
    if not isinstance(cfg.get("abort_flag"), str) or not cfg["abort_flag"]:
        raise ValueError("abort_flag must be a non-empty string")
    if not isinstance(cfg.get("batches"), list) or not cfg["batches"]:
        raise ValueError("batches must be a non-empty list")
    for i, b in enumerate(cfg["batches"]):
        if not isinstance(b, dict):
            raise ValueError(f"batch {i} must be an object")
        for k in ("name", "repo", "mount", "password_file"):
            if not isinstance(b.get(k), str) or not b[k]:
                raise ValueError(f"batch {i} missing/invalid {k}")
        b.setdefault("tag", "scheduled")
