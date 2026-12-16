"""TDD tests for Managed Identity (D-18) and abort gating in worm_copy.py [P-2] [P-3]."""
import json
from pathlib import Path
from types import SimpleNamespace

from services.restic_wrapper import worm_copy


def _write_cfg(tmp_path: Path, auth_mode: str = "msi", enabled: bool = True) -> Path:
    cfg = {
        "abort_flag": str(tmp_path / "ABORT"),
        "log_path": str(tmp_path / "wrapper.jsonl"),
        "restic_bin": "restic",
        "batches": [
            {
                "name": "prod-01",
                "vm": "app-01",
                "repo": str(tmp_path / "repo-prod"),
                "mount": str(tmp_path / "mnt-app"),
                "password_file": str(tmp_path / "prod.pwd"),
            },
        ],
        "worm": {
            "enabled": enabled,
            "auth_mode": auth_mode,
            "method": "copy",
            "azcopy_bin": "azcopy",
            "container_url": "https://strrbhub.blob.core.windows.net/worm-backups",
            "log_prefix": "_meta/logs",
            "meta_dir": str(tmp_path / "meta"),
        },
    }
    p = tmp_path / "conf.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return p


def test_msi_mode_uploads_without_sas_and_sets_azcopy_msi_env(tmp_path, monkeypatch):
    cfg_path = _write_cfg(tmp_path, auth_mode="msi")
    calls = []

    def fake_run(cmd, env=None):
        calls.append((cmd, env))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(worm_copy, "_run", fake_run)
    rc = worm_copy.run_worm_copy(str(cfg_path))
    assert rc == 0
    assert len(calls) == 3  # restic check, azcopy repo, azcopy meta
    assert calls[0][0][:1] == ["restic"] and "check" in calls[0][0]
    upload_cmd, upload_env = calls[1]
    assert upload_cmd[0] == "azcopy"
    assert upload_cmd[1] == "copy"
    assert upload_cmd[3] == "https://strrbhub.blob.core.windows.net/worm-backups"
    assert "?" not in upload_cmd[3]
    assert upload_env["AZCOPY_AUTO_LOGIN_TYPE"] == "MSI"
    meta_cmd, meta_env = calls[2]
    assert "/_meta/logs/" in meta_cmd[3]
    assert meta_env["AZCOPY_AUTO_LOGIN_TYPE"] == "MSI"


def test_msi_mode_honors_abort_flag_preflight(tmp_path, monkeypatch):
    cfg_path = _write_cfg(tmp_path, auth_mode="msi")
    (tmp_path / "ABORT").write_text("stop\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(worm_copy, "_run", lambda cmd, env=None: calls.append(cmd))

    rc = worm_copy.run_worm_copy(str(cfg_path))
    assert rc == 3
    assert calls == []


def test_invalid_auth_mode_fails_closed(tmp_path):
    cfg_path = _write_cfg(tmp_path, auth_mode="account-key")
    assert worm_copy.run_worm_copy(str(cfg_path)) == 2
