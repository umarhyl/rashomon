"""Read-only sshfs mount helpers (M2, P-1/P-3).

No secrets are printed. All paths/hosts come from config or CLI args.
Fail-closed: mount is considered usable only when mountpoint -q succeeds.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional


def _run(cmd: List[str]) -> int:
    p = subprocess.run(cmd)
    return p.returncode


def mount_sshfs(
    *,
    sshfs_bin: str = "sshfs",
    mountpoint_bin: str = "mountpoint",
    remote: str,
    mount_point: str,
    identity_file: str,
    port: int = 22,
    options: Optional[List[str]] = None,
    env_extra: Optional[dict] = None,
) -> int:
    Path(mount_point).mkdir(parents=True, exist_ok=True)
    # fail closed if already mounted? we treat as ok but verify
    check = subprocess.run([mountpoint_bin, "-q", mount_point])
    if check.returncode == 0:
        print(f"mounts: already mounted: {mount_point}")
        return 0

    # sshfs must stay in the foreground: a daemonized sshfs under a
    # systemd oneshot unit is reaped at cgroup cleanup and the pull
    # silently unmounts (found live in the E-17 drill)
    base_opts = [
        "ro",
        "reconnect",
        "ServerAliveInterval=15",
        "ServerAliveCountMax=3",
        "StrictHostKeyChecking=yes",
        f"IdentityFile={identity_file}",
        f"Port={port}",
        "IdentitiesOnly=yes",
        "BatchMode=yes",
    ]
    if options:
        base_opts.extend(options)
    cmd = [sshfs_bin, "-f", remote, mount_point, "-o", ",".join(base_opts)]
    env = {**os.environ, **(env_extra or {})}
    p = subprocess.run(cmd, env=env)
    rc = p.returncode
    if rc != 0:
        print(f"mounts: sshfs failed rc={rc}", file=sys.stderr)
        return rc
    # fail-closed verification
    verify = subprocess.run([mountpoint_bin, "-q", mount_point])
    if verify.returncode != 0:
        print("mounts: mountpoint verification failed after sshfs", file=sys.stderr)
        return 2
    print(f"mounts: mounted {mount_point}")
    return 0


def unmount(
    *,
    fusermount_bin: str = "fusermount3",
    mount_point: str,
) -> int:
    cmd = [fusermount_bin, "-u", mount_point]
    rc = _run(cmd)
    if rc != 0:
        # fallback name
        if fusermount_bin == "fusermount3":
            rc = _run(["fusermount", "-u", mount_point])
    return rc


def status(*, mountpoint_bin: str = "mountpoint", mount_point: str) -> int:
    rc = subprocess.run([mountpoint_bin, "-q", mount_point]).returncode
    if rc == 0:
        print(f"mounted: {mount_point}")
        return 0
    print(f"not-mounted: {mount_point}")
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="sshfs read-only mount helper")
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("mount")
    m.add_argument("--remote", required=True, help="user@host:/path")
    m.add_argument("--mount-point", required=True)
    m.add_argument("--identity-file", required=True)
    m.add_argument("--port", type=int, default=22)
    m.add_argument("--sshfs-bin", default=os.environ.get("RRB_SSHFS_BIN", "sshfs"))
    m.add_argument("--mountpoint-bin", default=os.environ.get("RRB_MOUNTPOINT_BIN", "mountpoint"))
    m.add_argument("--option", action="append", default=[])

    u = sub.add_parser("unmount")
    u.add_argument("--mount-point", required=True)
    u.add_argument("--fusermount-bin", default=os.environ.get("RRB_FUSERMOUNT_BIN", "fusermount3"))

    s = sub.add_parser("status")
    s.add_argument("--mount-point", required=True)
    s.add_argument("--mountpoint-bin", default=os.environ.get("RRB_MOUNTPOINT_BIN", "mountpoint"))

    args = ap.parse_args(argv)
    if args.cmd == "mount":
        return mount_sshfs(
            sshfs_bin=args.sshfs_bin,
            mountpoint_bin=args.mountpoint_bin,
            remote=args.remote,
            mount_point=args.mount_point,
            identity_file=args.identity_file,
            port=args.port,
            options=args.option,
        )
    if args.cmd == "unmount":
        return unmount(fusermount_bin=args.fusermount_bin, mount_point=args.mount_point)
    if args.cmd == "status":
        return status(mountpoint_bin=args.mountpoint_bin, mount_point=args.mount_point)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
