"""Tests for tools/sas_check.sh (M2, P-2/P-3).

Uses fake SAS strings and a stub azcopy binary. No real secrets, no network.
"""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "sas_check.sh"


def _run(args, env=None):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", str(SCRIPT)] + args,
        capture_output=True,
        text=True,
        env=e,
    )


def test_check_sas_accepts_create_only_container_scoped():
    # fake SAS: sp=c, sr=c, se within 1 hour from "now" relative check is hard;
    # script supports --now-epoch for deterministic tests.
    sas = "sv=2024-01-01&sr=c&sp=c&se=2026-12-14T09:00:00Z&sig=FAKEFAKESIG"
    r = _run([
        "check-sas",
        "--sas-env", "TEST_SAS",
        "--max-ttl-seconds", "3600",
        "--now-epoch", "1797235200",  # 2026-12-14T08:00:00Z
    ], env={"TEST_SAS": sas})
    assert r.returncode == 0, r.stdout + r.stderr
    # must not leak SAS
    assert "FAKEFAKESIG" not in r.stdout
    assert "FAKEFAKESIG" not in r.stderr
    assert "TEST_SAS" in (r.stdout + r.stderr) or "OK" in (r.stdout + r.stderr)


def test_check_sas_rejects_cw():
    sas = "sv=2024-01-01&sr=c&sp=cw&se=2026-12-14T09:00:00Z&sig=FAKE"
    r = _run(["check-sas", "--sas-env", "TEST_SAS", "--max-ttl-seconds", "3600", "--now-epoch", "1797235200"], env={"TEST_SAS": sas})
    assert r.returncode != 0


def test_check_sas_accepts_url_encoded_expiry():
    sas = "sv=2024-01-01&sr=c&sp=c&se=2026-12-14T09%3A00%3a00Z&sig=FAKE"
    r = _run(["check-sas", "--sas-env", "TEST_SAS", "--max-ttl-seconds", "3600",
              "--now-epoch", "1797235200"], env={"TEST_SAS": sas})
    assert r.returncode == 0, r.stderr
    assert "FAKE" not in r.stdout + r.stderr


def test_check_sas_rejects_rl():
    sas = "sv=2024-01-01&sr=c&sp=rl&se=2026-12-14T09:00:00Z&sig=FAKE"
    r = _run(["check-sas", "--sas-env", "TEST_SAS", "--max-ttl-seconds", "3600", "--now-epoch", "1797235200"], env={"TEST_SAS": sas})
    assert r.returncode != 0


def test_check_sas_rejects_missing_se():
    sas = "sv=2024-01-01&sr=c&sp=c&sig=FAKE"
    r = _run(["check-sas", "--sas-env", "TEST_SAS", "--max-ttl-seconds", "3600", "--now-epoch", "1797235200"], env={"TEST_SAS": sas})
    assert r.returncode != 0


def test_check_sas_rejects_ttl_too_long():
    sas = "sv=2024-01-01&sr=c&sp=c&se=2026-12-15T08:00:00Z&sig=FAKE"
    r = _run(["check-sas", "--sas-env", "TEST_SAS", "--max-ttl-seconds", "3600", "--now-epoch", "1797235200"], env={"TEST_SAS": sas})
    assert r.returncode != 0


def test_dry_run_refuses_worm_backups_container():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        stub = td / "azcopy"
        stub.write_text("#!/bin/sh\necho DRYRUN\nexit 0\n")
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        r = _run([
            "dry-run",
            "--container-url-env", "TEST_URL",
            "--sas-env", "TEST_SAS",
            "--azcopy-bin", str(stub),
        ], env={
            "TEST_URL": "https://example.blob.core.windows.net/worm-backups",
            "TEST_SAS": "sv=2024-01-01&sr=c&sp=c&se=2026-12-14T09:00:00Z&sig=FAKE",
        })
        assert r.returncode != 0
        assert "worm-backups" in (r.stdout + r.stderr).lower() or "refus" in (r.stdout + r.stderr).lower()


def test_dry_run_uses_stub_azcopy_for_scratch():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        stub = td / "azcopy"
        stub.write_text("#!/bin/sh\n# record args\necho \"$@\" > \"$STUB_OUT\"\nexit 0\n")
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        out = td / "args.txt"
        r = _run([
            "dry-run",
            "--container-url-env", "TEST_URL",
            "--sas-env", "TEST_SAS",
            "--azcopy-bin", str(stub),
        ], env={
            "TEST_URL": "https://example.blob.core.windows.net/scratch",
            "TEST_SAS": "sv=2024-01-01&sr=c&sp=c&se=2026-12-14T09:00:00Z&sig=FAKE",
            "STUB_OUT": str(out),
        })
        assert r.returncode == 0, r.stdout + r.stderr
        # must not leak SAS
        assert "FAKE" not in r.stdout
        assert "FAKE" not in r.stderr
