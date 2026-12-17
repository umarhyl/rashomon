import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.restic_wrapper.snapshots_cache import build_snapshot_cache


@pytest.mark.parametrize("stats,expected,reason", [
    ([{"struct_type": "node", "type": "file"}], True, None),
    ([{"struct_type": "node", "type": "dir"}], False, "empty"),
    ([{"struct_type": "node"}], False, "content check"),
    ([{"struct_type": "unknown"}], False, "content check"),
    ([None], False, "content check"),
])
def test_latest_snapshot_content_controls_status(monkeypatch, tmp_path, stats, expected, reason):
    calls = []
    snapshots = [
        {"id": "older", "time": "2026-12-16T00:00:00Z"},
        {"id": "newer", "time": "2026-12-17T00:00:00Z"},
    ]

    def restic(cmd, **kwargs):
        calls.append(cmd)
        result = (json.dumps(snapshots) if "snapshots" in cmd else
                  "\n".join(map(json.dumps, [{"struct_type": "snapshot"}] + stats)))
        return SimpleNamespace(returncode=0, stdout=result, stderr="")

    monkeypatch.setattr("subprocess.run", restic)
    monkeypatch.setattr("services.restic_wrapper.snapshots_cache._atomic_write_json",
                        lambda path, obj: Path(path).write_text(json.dumps(obj)))
    output = tmp_path / "snap.json"
    rc = build_snapshot_cache(restic_bin="restic", repo="repo", password_file="pwd",
                              vm="app-01", out_path=str(output))
    record = json.loads(output.read_text())
    assert record["ok"] is expected
    assert (rc == 0) is expected
    if reason:
        assert reason in record["error"].lower()
    assert len(calls) == 2
    assert "ls" in calls[1] and "newer" in calls[1] and "--no-lock" in calls[1]


def test_snapshot_content_command_failure_is_not_healthy(monkeypatch, tmp_path):
    def restic(cmd, **kwargs):
        if "snapshots" in cmd:
            return SimpleNamespace(returncode=0, stdout=json.dumps([
                {"id": "a", "time": "2026-12-16T00:00:00Z"},
                {"id": "b", "time": "2026-12-17T00:00:00Z"},
            ]), stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="failure")

    monkeypatch.setattr("subprocess.run", restic)
    output = tmp_path / "snap.json"
    assert build_snapshot_cache(restic_bin="restic", repo="repo", password_file="pwd",
                                vm="db-01", out_path=str(output)) == 1
    record = json.loads(output.read_text())
    assert not record["ok"] and "content check" in record["error"].lower()


def test_empty_content_reaches_snapshot_api(tmp_path):
    from dash.app import create_app
    from dash.puller import pull_snapshots

    record = {"schema": "snap/1", "ok": False, "vm": "app-01",
              "error": "latest snapshot abc is empty (0 files)", "generations": 2,
              "snapshots": [{"id": "abc", "time": "2026-12-17T00:00:00Z", "tag": "scheduled"},
                            {"id": "old", "time": "2026-12-16T00:00:00Z", "tag": "scheduled"}]}

    class Source:
        def get(self, host, path):
            return json.dumps(record).encode() if path == "/snapshots/snap-app-01.json" else None

    pull_snapshots(Source(), tmp_path)
    source, = create_app(tmp_path).test_client().get("/api/snapshots").get_json()["sources"]
    assert source["ok"] is False and "empty" in source["error"]
