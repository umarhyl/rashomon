"""Publish snap/1 caches for all configured repos.

Used by snapshots-cache.service. Reads repo list from the single config file.
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional

from .config import load_config
from .snapshots_cache import build_snapshot_cache
from .content_verify import publish_check


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    config_path = None
    if len(argv) == 2 and argv[0] in ("--config", "-c"):
        config_path = argv[1]
    elif len(argv) == 1:
        config_path = argv[0]
    elif argv:
        print("usage: python -m services.restic_wrapper.snapshots_cache_all [--config PATH]", file=sys.stderr)
        return 2

    cfg = load_config(config_path)
    out_dir = os.environ.get("RRB_SNAPSHOTS_OUT_DIR", "/var/lib/rrb/snapshots")
    restic_bin = cfg.get("restic_bin", "restic")
    rc_all = 0
    for b in cfg.get("batches", []):
        vm = b.get("vm") or ("app-01" if b.get("name") == "prod-01" else b.get("name"))
        name = b.get("name")
        out = os.path.join(out_dir, f"snap-{name}.json")
        rc = build_snapshot_cache(
            restic_bin=restic_bin,
            repo=b["repo"],
            password_file=b["password_file"],
            vm=vm,
            out_path=out,
        )
        if rc != 0:
            rc_all = rc
        try:
            result = publish_check(restic_bin, b["repo"], b["password_file"], vm, b["mount"],
                                   os.path.join("/etc/rrb/baselines", f"{vm}.sha256"), out,
                                   os.path.join(out_dir, f"check-{name}.json"))
            if result["status"] != "verified":
                rc_all = 1
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"snapshot verification failed for {vm}: {type(error).__name__}", file=sys.stderr)
            rc_all = 1
    return rc_all


if __name__ == "__main__":
    raise SystemExit(main())
