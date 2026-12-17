import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from services.restic_wrapper.content_verify import compare_baseline, verify_snapshot, publish_check


def digest(data):
    return hashlib.sha256(data).hexdigest()


def test_compare_reports_missing_changed_and_extra(tmp_path):
    root = tmp_path / "restored"
    root.mkdir()
    (root / "same").write_bytes(b"same")
    (root / "changed").write_bytes(b"new")
    (root / "extra").write_bytes(b"extra")
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'same')}  ./same\n{digest(b'old')}  changed\n{digest(b'x')}  missing\n")
    result = compare_baseline(root, baseline)
    assert result == {"expected_files": 3, "matched_files": 1, "missing_files": 1,
                      "changed_files": 1, "extra_files": 1}


def test_compare_does_not_ignore_directory_read_errors(monkeypatch, tmp_path):
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'x')}  x\n")
    def walk(root, **kwargs):
        kwargs["onerror"](PermissionError("unreadable"))
        yield
    monkeypatch.setattr("services.restic_wrapper.content_verify.os.walk", walk)
    with pytest.raises(PermissionError):
        compare_baseline(tmp_path, baseline)


@pytest.mark.parametrize("entry", ["", "bogus  a", "a" * 64 + "  ../escape", "a" * 64 + "  /absolute"])
def test_compare_rejects_invalid_or_empty_baseline(tmp_path, entry):
    baseline = tmp_path / "baseline"
    baseline.write_text(entry)
    with pytest.raises(ValueError):
        compare_baseline(tmp_path, baseline)


def test_snapshot_restore_and_compare(monkeypatch, tmp_path):
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'original')}  file.txt\n")

    def restore(cmd, **kwargs):
        if "stats" in cmd:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"total_size": 8}).encode())
        assert "--verify" in cmd and "--no-lock" in cmd and "snap123" in cmd
        target = __import__("pathlib").Path(cmd[cmd.index("--target") + 1]) / "mnt/pull/app-01"
        target.mkdir(parents=True)
        (target / "file.txt").write_bytes(b"original")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", restore)
    result = verify_snapshot("restic", "repo", "password", "snap123", "/mnt/pull/app-01", baseline)
    assert result["status"] == "verified" and result["matched_files"] == 1
    assert result["baseline_sha256"] == digest(baseline.read_bytes())


def test_snapshot_failed_restore_is_not_verified(monkeypatch, tmp_path):
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'original')}  file.txt\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1))
    result = verify_snapshot("restic", "repo", "password", "snap123", "/mnt/pull/app-01", baseline)
    assert result["status"] == "verification-error" and result["matched_files"] == 0


def test_snapshot_refuses_restore_when_space_is_insufficient(monkeypatch, tmp_path):
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'original')}  file.txt\n")
    calls = []
    def restic(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"total_size": 10**18}).encode())
    monkeypatch.setattr(subprocess, "run", restic)
    result = verify_snapshot("restic", "repo", "password", "snap123", "/mnt/pull/app-01", baseline)
    assert result["status"] == "verification-error"
    assert len(calls) == 1 and "stats" in calls[0]


def test_publisher_checks_new_snapshot_and_reuses_verified_result(monkeypatch, tmp_path):
    from pathlib import Path
    baseline = tmp_path / "baseline"
    baseline.write_text(f"{digest(b'data')}  file\n")
    cache = tmp_path / "snap.json"
    cache.write_text(json.dumps({"snapshots": [
        {"id": "old", "time": "2026-12-16T00:00:00Z"},
        {"id": "new", "time": "2026-12-17T00:00:00Z"}]}))
    calls = []
    def verify(*args):
        calls.append(args)
        return {"baseline_sha256": digest(baseline.read_bytes()), "status": "verified",
                "expected_files": 1, "matched_files": 1, "missing_files": 0,
                "changed_files": 0, "extra_files": 0}
    monkeypatch.setattr("services.restic_wrapper.content_verify.verify_snapshot", verify)
    monkeypatch.setattr("services.restic_wrapper.content_verify._atomic_write_json",
                        lambda path, data: Path(path).write_text(json.dumps(data)))
    args = ("restic", "repo", "password", "app-01", "/mnt/pull/app-01", baseline, cache, tmp_path / "check.json")
    publish_check(*args)
    publish_check(*args)
    record = json.loads((tmp_path / "check.json").read_text())
    assert record["schema"] == "backup-check/1" and record["snapshot_id"] == "new"
    assert len(calls) == 1


def test_cache_runner_checks_both_configured_repositories(monkeypatch, tmp_path):
    from services.restic_wrapper import snapshots_cache_all
    batches = [{"name": "prod-01", "vm": "app-01", "repo": "app", "mount": "/mnt/pull/app-01", "password_file": "a"},
               {"name": "db-01", "vm": "db-01", "repo": "db", "mount": "/mnt/pull/db-01", "password_file": "b"}]
    monkeypatch.setattr(snapshots_cache_all, "load_config", lambda _: {"batches": batches})
    monkeypatch.setattr(snapshots_cache_all, "build_snapshot_cache", lambda **_: 0)
    checks = []
    monkeypatch.setattr(snapshots_cache_all, "publish_check", lambda *args: checks.append(args) or {"status": "verified"})
    monkeypatch.setenv("RRB_SNAPSHOTS_OUT_DIR", str(tmp_path))
    assert snapshots_cache_all.main([]) == 0
    assert [check[3] for check in checks] == ["app-01", "db-01"]
