"""Abort gate + fail-closed tests for restic wrapper (M2, P-5c).

These tests use fake binaries (restic, mountpoint) in a temp PATH.
They are RED until services.restic_wrapper.backup exists.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _write_exe(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _make_fake_restic(bin_dir: Path, log_path: Path) -> None:
    # logs invocations; "backup" creates a marker file to simulate snapshot creation
    _write_exe(
        bin_dir / "restic",
        "#!/usr/bin/env python3\n"
        "import os, sys, json, datetime\n"
        f"log = {str(log_path)!r}\n"
        "args = sys.argv[1:]\n"
        "with open(log,'a') as f: f.write(json.dumps(args)+'\\n')\n"
        "if 'backup' in args:\n"
        "    # simulate snapshot by touching a marker in repo (arg after -r)\n"
        "    repo = None\n"
        "    for i,a in enumerate(args):\n"
        "        if a == '-r' and i+1 < len(args): repo = args[i+1]\n"
        "    if repo:\n"
        "        p = os.path.join(repo, 'snapshots.log')\n"
        "        n = 0\n"
        "        if os.path.exists(p):\n"
        "            n = sum(1 for _ in open(p))\n"
        "        with open(p,'a') as f: f.write(f'snap-{n+1}\\n')\n"
        "    print('backup ok')\n"
        "    sys.exit(0)\n"
        "if 'snapshots' in args:\n"
        "    repo = None\n"
        "    for i,a in enumerate(args):\n"
        "        if a == '-r' and i+1 < len(args): repo = args[i+1]\n"
        "    snaps = []\n"
        "    if repo:\n"
        "        p = os.path.join(repo,'snapshots.log')\n"
        "        if os.path.exists(p):\n"
        "            for i,line in enumerate(open(p),1):\n"
        "                snaps.append({'id':f'id{i}','time':'2026-12-14T00:00:00Z','paths':[],'tags':['scheduled']})\n"
        "    print(json.dumps(snaps))\n"
        "    sys.exit(0)\n"
        "print('ok')\n"
        "sys.exit(0)\n",
    )


def _make_fake_mountpoint(bin_dir: Path, fail_mount: str | None = None) -> None:
    # mountpoint -q <path> : exit 0 if mounted, 1 if not
    _write_exe(
        bin_dir / "mountpoint",
        "#!/bin/sh\n"
        f"FAIL={fail_mount or ''}\n"
        'if [ "$1" = "-q" ]; then shift; fi\n'
        'if [ -n "$FAIL" ] && [ "$1" = "$FAIL" ]; then exit 1; fi\n'
        "exit 0\n",
    )


def _base_config(tmp: Path, abort_flag: Path, bin_dir: Path, repos: list[dict]) -> Path:
    cfg = {
        "abort_flag": str(abort_flag),
        "abort_strict": False,
        "restic_bin": str(bin_dir / "restic"),
        "mountpoint_bin": str(bin_dir / "mountpoint"),
        "log_path": str(tmp / "wrapper.log.jsonl"),
        "batches": repos,
    }
    p = tmp / "config.json"
    p.write_text(json.dumps(cfg))
    return p


def _setup(tmp: Path, *, make_abort: bool = False, fail_mount: str | None = None, nrepos: int = 2):
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    log = tmp / "restic-invocations.jsonl"
    _make_fake_restic(bin_dir, log)
    _make_fake_mountpoint(bin_dir, fail_mount=fail_mount)
    abort_flag = tmp / "ABORT"
    if make_abort:
        abort_flag.write_text("abort\n")
    repos = []
    for i in range(nrepos):
        repo = tmp / f"repo{i+1}"
        repo.mkdir()
        mnt = tmp / f"mnt{i+1}"
        mnt.mkdir()
        pwd = tmp / f"pwd{i+1}.pwd"
        pwd.write_text("fake\n")
        repos.append({
            "name": f"repo{i+1}",
            "repo": str(repo),
            "mount": str(mnt),
            "password_file": str(pwd),
            "tag": "scheduled",
        })
    cfg = _base_config(tmp, abort_flag, bin_dir, repos)
    return cfg, log, repos, abort_flag


def _snapshot_counts(repos):
    counts = []
    for r in repos:
        p = Path(r["repo"]) / "snapshots.log"
        counts.append(sum(1 for _ in open(p)) if p.exists() else 0)
    return counts


def test_abort_preflight_exits_nonzero_and_never_calls_restic(tmp_path=None):
    import tempfile
    from services.restic_wrapper.backup import run_backup

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cfg, log, repos, _ = _setup(tmp, make_abort=True)
        rc = run_backup(str(cfg))
        assert rc != 0
        # restic never invoked
        assert (not log.exists()) or log.read_text().strip() == ""
        # repos untouched
        assert _snapshot_counts(repos) == [0, 0]


def test_abort_between_batches_stops_and_keeps_snapshot_count(tmp_path=None):
    import tempfile
    from services.restic_wrapper.backup import run_backup

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cfg, log, repos, abort_flag = _setup(tmp, make_abort=False, nrepos=2)
        # make restic create ABORT after first backup batch completes
        # replace restic with one that sets abort flag after first backup
        bin_dir = tmp / "bin"
        _write_exe(
            bin_dir / "restic",
            "#!/usr/bin/env python3\n"
            "import os, sys, json\n"
            f"log = {str(log)!r}\n"
            f"abort_flag = {str(abort_flag)!r}\n"
            "args = sys.argv[1:]\n"
            "with open(log,'a') as f: f.write(json.dumps(args)+'\\n')\n"
            "if 'backup' in args:\n"
            "    repo = None\n"
            "    for i,a in enumerate(args):\n"
            "        if a == '-r' and i+1 < len(args): repo = args[i+1]\n"
            "    if repo:\n"
            "        p = os.path.join(repo, 'snapshots.log')\n"
            "        n = 0\n"
            "        if os.path.exists(p): n = sum(1 for _ in open(p))\n"
            "        with open(p,'a') as f: f.write(f'snap-{n+1}\\n')\n"
            "    # simulate external abort request after first batch finishes\n"
            "    count = sum(1 for _ in open(log))\n"
            "    if count == 1:\n"
            "        open(abort_flag,'w').write('abort\\n')\n"
            "    print('backup ok')\n"
            "    sys.exit(0)\n"
            "print('ok'); sys.exit(0)\n",
        )
        rc = run_backup(str(cfg))
        assert rc != 0
        # first repo got one snapshot, second got none (aborted before second batch)
        assert _snapshot_counts(repos) == [1, 0]
        # total backup invocations == 1
        inv = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
        backups = [a for a in inv if 'backup' in a]
        assert len(backups) == 1


def test_mountpoint_fail_closed(tmp_path=None):
    import tempfile
    from services.restic_wrapper.backup import run_backup

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cfg, log, repos, _ = _setup(tmp, make_abort=False, nrepos=1)
        # make mountpoint fail for the mount
        bin_dir = tmp / "bin"
        fail_mount = repos[0]["mount"]
        _make_fake_mountpoint(bin_dir, fail_mount=fail_mount)
        rc = run_backup(str(cfg))
        assert rc != 0
        # restic never invoked
        assert (not log.exists()) or log.read_text().strip() == ""
        assert _snapshot_counts(repos) == [0]


def test_happy_path_one_backup_per_repo(tmp_path=None):
    import tempfile
    from services.restic_wrapper.backup import run_backup

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cfg, log, repos, _ = _setup(tmp, make_abort=False, nrepos=2)
        rc = run_backup(str(cfg))
        assert rc == 0
        assert _snapshot_counts(repos) == [1, 1]
        inv = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
        backups = [a for a in inv if 'backup' in a]
        assert len(backups) == 2
        # each backup uses --password-file and -r
        for b in backups:
            assert "--password-file" in b
            assert "-r" in b
            assert "--tag" in b


def test_forbidden_strings_absent_from_m2_code():
    # grep for forbidden tokens in M2-owned files
    import subprocess
    roots = [
        "services/restic_wrapper",
        "tools/sas_check.sh",
        "tests/test_abort_gate.py",
        "tests/test_snapshots_schema.py",
        "tests/test_sas_check.py",
        "tests/gate",
    ]
    forbidden = ["forget", "prune", "rsync ", ":873", "NOPASSWD"]
    # also check for bare 'rsync' and '873' as tokens in scripts/config (careful not to flag docs)
    found = []
    for root in roots:
        p = ROOT / root
        if not p.exists():
            continue
        files = [p] if p.is_file() else [x for x in p.rglob("*") if x.is_file()]
        for f in files:
            try:
                text = f.read_text(errors="ignore")
            except Exception:
                continue
            low = text.lower()
            for tok in ["forget", "prune", "nopasswd"]:
                if tok in low:
                    # allow this test file mentioning them as strings? no - this test mentions them
                    # skip self
                    if f.name == "test_abort_gate.py":
                        continue
                    found.append((str(f.relative_to(ROOT)), tok))
            # rsync / 873: check as words/tokens
            import re
            if f.name == "test_abort_gate.py":
                continue
            if re.search(r"\brsync\b", low):
                found.append((str(f.relative_to(ROOT)), "rsync"))
            if re.search(r"(?<![0-9])873(?![0-9])", text):
                found.append((str(f.relative_to(ROOT)), "873"))
    assert found == [], f"forbidden tokens found: {found}"
