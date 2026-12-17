"""Tests for sshfs mount helpers (M2) using stub binaries."""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _write_exe(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_mount_fails_closed_when_mountpoint_check_fails():
    from services.restic_wrapper.mounts import mount_sshfs

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bin_dir = td / "bin"
        bin_dir.mkdir()
        mnt = td / "mnt"
        mnt.mkdir()
        # sshfs stub: succeeds but does not actually mount
        _write_exe(bin_dir / "sshfs", "#!/bin/sh\nexit 0\n")
        # mountpoint stub: always not mounted
        _write_exe(bin_dir / "mountpoint", "#!/bin/sh\nexit 1\n")
        rc = mount_sshfs(
            sshfs_bin=str(bin_dir / "sshfs"),
            mountpoint_bin=str(bin_dir / "mountpoint"),
            remote="user@host:/data",
            mount_point=str(mnt),
            identity_file=str(td / "id_ed25519"),
        )
        assert rc != 0


def test_mount_success_when_verified():
    from services.restic_wrapper.mounts import mount_sshfs

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bin_dir = td / "bin"
        bin_dir.mkdir()
        mnt = td / "mnt"
        _write_exe(bin_dir / "sshfs", "#!/bin/sh\nexit 0\n")
        # mountpoint -q returns 0 (mounted) on verify call; we simulate by always 0
        _write_exe(bin_dir / "mountpoint", "#!/bin/sh\nexit 0\n")
        rc = mount_sshfs(
            sshfs_bin=str(bin_dir / "sshfs"),
            mountpoint_bin=str(bin_dir / "mountpoint"),
            remote="user@host:/data",
            mount_point=str(mnt),
            identity_file=str(td / "id_ed25519"),
        )
        assert rc == 0


def test_sshfs_runs_in_foreground_for_systemd():
    # RED: a daemonized sshfs is reaped when the oneshot unit's cgroup
    # is cleaned, silently unmounting the pull (found live in the E-17
    # drill). The mount must hold sshfs in the foreground.
    from services.restic_wrapper.mounts import mount_sshfs

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bin_dir = td / "bin"
        bin_dir.mkdir()
        mnt = td / "mnt"
        argv_file = td / "argv.txt"
        mark = td / "mounted.mark"
        _write_exe(bin_dir / "sshfs", f'#!/bin/sh\nfor a in "$@"; do echo "$a" >> "{argv_file}"; done\ntouch "{mark}"\nexit 0\n')
        # mountpoint rc mirrors the sshfs stub marker: pre-check fails
        # (not mounted), verify passes (sshfs created the marker)
        _write_exe(bin_dir / "mountpoint", f'#!/bin/sh\n[ -e "{mark}" ]\n')
        rc = mount_sshfs(
            sshfs_bin=str(bin_dir / "sshfs"),
            mountpoint_bin=str(bin_dir / "mountpoint"),
            remote="user@host:/data",
            mount_point=str(mnt),
            identity_file=str(td / "id_ed25519"),
            env_extra={"ARGV_FILE": str(argv_file)},
        )
        assert rc == 0
        argv = argv_file.read_text().splitlines()
        assert "-f" in argv
