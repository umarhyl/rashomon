"""M4 read-only Flask API (F-13, F-14, P-5b, P-7).

Pure local-file reader of /var/lib/rrb (docs/files_layout.md). Serves the
read-only JSON API through Gunicorn on mgmt-01:8443. Alert clause text comes
from lib/policy_render.py for comparison by the Grafana data source.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify

from dash.puller import CHANGE_RATE_LIMIT, valid_record
from lib.policy_render import render

RTO_TARGET_S = 1800
RPO_FRESH_S = 24 * 60 * 60
CHANGE_RATE_THRESHOLD_FILES = 200
CHANGE_RATE_WINDOW_S = 600
CHANGE_RATE_STALE_S = 90


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _read_jsonl(path: Path) -> list[dict]:
    from lib.wire import read_jsonl

    if not path.is_file():
        return []
    try:
        return read_jsonl(str(path))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []


def _load_snapshots(root: Path, now: datetime) -> dict:
    sources = []
    snap_dir = root / "snapshots"
    if snap_dir.is_dir():
        for path in sorted(snap_dir.glob("snap-*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not valid_record(record, "snapshots.json"):
                continue
            latest_at = None
            times = [s.get("time") for s in record.get("snapshots", []) if s.get("time")]
            if times:
                latest_at = max(times)
            age = None
            latest_dt = _parse_ts(latest_at)
            if latest_dt is not None:
                age = max(0, int((now - latest_dt).total_seconds()))
            entry = {
                "file": path.name,
                "schema": record["schema"],
                "ok": record["ok"],
                "vm": record.get("vm"),
                "snapshots": record["snapshots"],
                "generations": record["generations"],
                "latest_at": latest_at,
                "age_seconds": age,
                "fresh": age is not None and age <= RPO_FRESH_S,
            }
            if "error" in record:
                entry["error"] = record["error"]
            sources.append(entry)
    return {"sources": sources}


def _load_change_rate(root: Path, now: datetime | None = None) -> dict:
    if now is None:
        now = _utc_now()
    records = _read_jsonl(root / "change-rate" / "change-rate.jsonl")
    samples = [
        record for record in records
        if valid_record(record, "change_rate.json")
    ]
    samples.sort(key=lambda r: (_parse_ts(r["ts"]), json.dumps(r, sort_keys=True)))
    samples = samples[-CHANGE_RATE_LIMIT:]
    sources = []
    for vm, tree in (("app-01", "/srv/pubfiles"), ("db-01", "/srv/dbdumps")):
        latest_source = next((s for s in reversed(samples) if s["vm"] == vm), None)
        source_age = None
        if latest_source is not None:
            source_age = max(0, int((now - _parse_ts(latest_source["ts"])).total_seconds()))
        sources.append({
            "vm": vm, "watched_tree": tree, "available": latest_source is not None,
            "stale": source_age is None or source_age > CHANGE_RATE_STALE_S,
            "age_seconds": source_age,
            "latest_ts": latest_source["ts"] if latest_source else None,
            "file_count": latest_source["file_count"] if latest_source else None,
            "observed_s": latest_source.get("observed_s") if latest_source else None,
        })
    base = {
        "threshold_files": CHANGE_RATE_THRESHOLD_FILES,
        "window_s": CHANGE_RATE_WINDOW_S,
        "sources": sources,
    }
    if not samples:
        return {
            **base,
            "available": False,
            "stale": False,
            "reason": (
                "No change-rate samples yet "
                "(M3 producer writes /var/lib/rrb-m3/change-rate.jsonl)."
            ),
            "samples": [],
            "latest": None,
            "latest_ts": None,
            "file_count": None,
            "age_seconds": None,
        }

    latest = samples[-1]
    latest_ts = latest["ts"]
    latest_dt = _parse_ts(latest_ts)
    age = None
    if latest_dt is not None:
        age = max(0, int((now - latest_dt).total_seconds()))
    stale = age is None or age > CHANGE_RATE_STALE_S
    reason = None
    if stale:
        if age is None:
            reason = "Latest change-rate sample has an unreadable timestamp."
        else:
            reason = f"Latest change-rate sample is {age}s old; producer may be stale."
    return {
        **base,
        "available": True,
        "stale": stale,
        "reason": reason,
        "samples": samples,
        "latest": latest,
        "latest_ts": latest_ts,
        "file_count": latest["file_count"],
        "observed_s": latest.get("observed_s"),
        "age_seconds": age,
    }


def _load_alerts(root: Path) -> list[dict]:
    records = _read_jsonl(root / "alerts" / "alerts.jsonl")
    alerts = []
    for record in records:
        if not valid_record(record, "alert_record.json"):
            continue
        try:
            clause = render(record["policy_ref"], record["type"])
        except (KeyError, OSError):
            clause = None
        alerts.append({**record, "clause_text": clause})
    return alerts


def _load_deny(root: Path) -> list[dict]:
    records = _read_jsonl(root / "deny" / "deny.jsonl")
    return [r for r in records if valid_record(r, "deny.json")]


def _load_restore(root: Path) -> dict:
    events = [
        r for r in _read_jsonl(root / "restore" / "restore-latest.jsonl")
        if valid_record(r, "restore_events.json")
    ]
    if not events:
        return {
            "events": [],
            "progress": {
                "status": "idle",
                "current_step": None,
                "started_at": None,
                "last_ts": None,
                "elapsed_s": 0,
                "files_done": 0,
                "files_total": 0,
                "verified": False,
                "rto_target_s": RTO_TARGET_S,
                "rto_ok": None,
            },
        }

    started_at = events[0]["ts"]
    last_ts = events[-1]["ts"]
    start_dt = _parse_ts(started_at)
    last_dt = _parse_ts(last_ts)
    elapsed = None
    if start_dt is not None and last_dt is not None:
        elapsed = max(0, int((last_dt - start_dt).total_seconds()))

    status = "in-progress"
    for event in events:
        if event.get("status") in ("fail", "aborted"):
            status = event["status"]
    report_ok = any(
        e.get("step") == "report" and e.get("status") == "ok" for e in events
    )
    if report_ok and status not in ("fail", "aborted"):
        status = "ok"

    files_done = 0
    files_total = 0
    for event in events:
        if "files_done" in event:
            files_done = event["files_done"]
        if "files_total" in event:
            files_total = event["files_total"]

    verified = any(
        e.get("step") == "verify" and e.get("status") == "ok" for e in events
    )
    return {
        "events": events,
        "progress": {
            "status": status,
            "current_step": events[-1].get("step"),
            "started_at": started_at,
            "last_ts": last_ts,
            "elapsed_s": elapsed or 0,
            "files_done": files_done,
            "files_total": files_total,
            "verified": verified,
            "rto_target_s": RTO_TARGET_S,
            "rto_ok": (elapsed or 0) <= RTO_TARGET_S,
        },
    }


def dashboard_state(root: Path) -> dict:
    now = _utc_now()
    return {
        "generated_at": _iso(now),
        "snapshots": _load_snapshots(root, now),
        "change_rate": _load_change_rate(root, now),
        "alerts": _load_alerts(root),
        "deny": _load_deny(root),
        "restore": _load_restore(root),
    }


def create_app(data_root=None) -> Flask:
    app = Flask(__name__, static_folder=None)
    root = Path(
        data_root
        if data_root is not None
        else os.environ.get("RRB_DATA_ROOT", "/var/lib/rrb")
    )
    app.config["RRB_DATA_ROOT"] = root

    @app.after_request
    def harden_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/api/state")
    def api_state():
        return jsonify(dashboard_state(root))

    @app.get("/api/snapshots")
    def api_snapshots():
        return jsonify(_load_snapshots(root, _utc_now()))

    @app.get("/api/change-rate")
    def api_change_rate():
        return jsonify(_load_change_rate(root, _utc_now()))

    @app.get("/api/alerts")
    def api_alerts():
        return jsonify({"alerts": _load_alerts(root)})

    @app.get("/api/backup-events")
    def api_backup_events():
        records = _read_jsonl(root / "backup-events" / "backup-events.jsonl")
        return jsonify({"events": [r for r in records if valid_record(r, "backup_event.json")]})

    @app.get("/api/deny")
    def api_deny():
        return jsonify({"deny": _load_deny(root)})

    @app.get("/api/restore")
    def api_restore():
        return jsonify(_load_restore(root))

    return app


app = create_app()
