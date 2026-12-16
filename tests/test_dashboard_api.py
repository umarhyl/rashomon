"""M4 Flask dashboard API tests (F-13, F-14, P-5b, P-7).

Runs against tests/fixtures copied into a temporary /var/lib/rrb tree, so no
Azure credentials or live hosts are needed (D1).
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import jsonschema

from lib.policy_render import render

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


def _schema(name: str) -> dict:
    return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))


def _build_root(tmp_path: Path, extra_alerts: list[dict] | None = None,
                invalid_alert: dict | None = None) -> Path:
    root = tmp_path / "rrb"
    (root / "alerts").mkdir(parents=True)
    (root / "deny").mkdir()
    (root / "snapshots").mkdir()
    (root / "restore").mkdir()

    lines = [
        line for line in (FIX / "alerts" / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for record in extra_alerts or []:
        lines.append(json.dumps(record))
    if invalid_alert is not None:
        lines.append(json.dumps(invalid_alert))
    (root / "alerts" / "alerts.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    shutil.copy(FIX / "deny" / "deny.jsonl", root / "deny" / "deny.jsonl")
    for path in (FIX / "snapshots").glob("snap-*.json"):
        shutil.copy(path, root / "snapshots" / path.name)
    shutil.copy(
        FIX / "restore" / "restore-latest.jsonl",
        root / "restore" / "restore-latest.jsonl",
    )
    return root


def _first_alert() -> dict:
    line = next(
        line for line in (FIX / "alerts" / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    return json.loads(line)


def test_state_returns_all_panels_from_fixtures(tmp_path):
    from dash.app import create_app

    root = _build_root(tmp_path)
    client = create_app(root).test_client()
    response = client.get("/api/state")
    assert response.status_code == 200
    state = response.get_json()

    assert state["snapshots"]["sources"]
    by_vm = {src["vm"]: src for src in state["snapshots"]["sources"]}
    assert set(by_vm) == {"app-01", "db-01"}
    assert by_vm["app-01"]["generations"] == 2
    assert by_vm["app-01"]["latest_at"] == "2026-12-14T09:00:00Z"
    assert isinstance(by_vm["app-01"]["fresh"], bool)

    change = state["change_rate"]
    assert change["available"] is False
    assert change["threshold_files"] == 200
    assert change["window_s"] == 600
    assert change["reason"]

    assert len(state["alerts"]) == 7
    for alert in state["alerts"]:
        assert alert["clause_text"] == render(alert["policy_ref"], alert["type"])
        assert alert["clause_text"] == alert["policy_text"]

    deny = state["deny"]
    assert len(deny) == 3
    for row in deny:
        jsonschema.validate(row, _schema("deny.json"))

    restore = state["restore"]
    expected_events = [
        json.loads(line)
        for line in (FIX / "restore" / "restore-latest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert restore["events"] == expected_events
    progress = restore["progress"]
    assert progress["status"] == "ok"
    assert progress["current_step"] == "report"
    assert progress["started_at"] == "2026-12-14T10:15:00Z"
    assert progress["last_ts"] == "2026-12-14T10:26:15Z"
    assert progress["elapsed_s"] == 675
    assert progress["files_done"] == 500
    assert progress["files_total"] == 500
    assert progress["verified"] is True
    assert progress["rto_target_s"] == 1800
    assert progress["rto_ok"] is True
    assert state["generated_at"].endswith("Z")


def test_mismatched_policy_text_is_exposed_not_hidden(tmp_path):
    from dash.app import create_app

    tampered = _first_alert()
    tampered["detected_at"] = "2026-12-14T11:00:00Z"
    tampered["policy_text"] = "TAMPERED alert body that does not match the frozen clause"
    invalid = {"schema": "alert/1", "type": "mass-change"}
    root = _build_root(tmp_path, extra_alerts=[tampered], invalid_alert=invalid)
    client = create_app(root).test_client()
    alerts = client.get("/api/state").get_json()["alerts"]
    assert len(alerts) == 8
    mismatch = alerts[-1]
    assert mismatch["policy_text"] == tampered["policy_text"]
    assert mismatch["clause_text"] == render(mismatch["policy_ref"], mismatch["type"])
    assert mismatch["policy_text"] != mismatch["clause_text"]
    matching = alerts[0]
    assert matching["policy_text"] == matching["clause_text"]


def test_individual_panel_endpoints_match_state(tmp_path):
    from dash.app import create_app

    root = _build_root(tmp_path)
    client = create_app(root).test_client()
    state = client.get("/api/state").get_json()

    assert client.get("/api/snapshots").get_json() == state["snapshots"]
    assert client.get("/api/change-rate").get_json() == state["change_rate"]
    assert client.get("/api/alerts").get_json() == {"alerts": state["alerts"]}
    assert client.get("/api/deny").get_json() == {"deny": state["deny"]}
    assert client.get("/api/restore").get_json() == state["restore"]


def test_empty_data_tree_renders_empty_panels(tmp_path):
    from dash.app import create_app

    root = tmp_path / "empty"
    root.mkdir()
    state = create_app(root).test_client().get("/api/state").get_json()
    assert state["snapshots"]["sources"] == []
    assert state["alerts"] == []
    assert state["deny"] == []
    assert state["restore"]["events"] == []
    assert state["restore"]["progress"]["status"] == "idle"


def test_api_is_read_only(tmp_path):
    from dash.app import create_app

    root = _build_root(tmp_path)
    client = create_app(root).test_client()
    assert client.post("/api/state").status_code == 405
    assert client.delete("/api/alerts").status_code == 405


def test_flask_serves_compiled_react_assets(tmp_path):
    from dash.app import create_app

    root = _build_root(tmp_path)
    client = create_app(root).test_client()
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '<div id="root">' in html
    assert "/static/" in html
    match = re.search(r'src="(/static/[^"]+\.js)"', html)
    assert match, "compiled React entry script not referenced from index.html"
    asset = client.get(match.group(1))
    assert asset.status_code == 200
    assert len(asset.data) > 100
    assert client.get("/api/state").headers.get("Cache-Control") == "no-store"
