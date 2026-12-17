"""Grafana views of the existing, schema-validated dashboard API."""

DATASOURCE_UID = "rrb-api"
DATASOURCE_TYPE = "yesoreyeram-infinity-datasource"
API_URL = "https://127.0.0.1:8443"


def datasource(ca_certificate):
    return {
        "name": "Rashomon API", "uid": DATASOURCE_UID, "type": DATASOURCE_TYPE,
        "access": "proxy",
        "jsonData": {
            "auth_method": "none", "allowedHosts": [API_URL],
            "tlsAuthWithCACert": True, "tlsSkipVerify": False, "serverName": "127.0.0.1",
        },
        "secureJsonData": {"tlsCACert": ca_certificate},
    }


def _target(url, selector, *, series=False):
    target = {
        "refId": "A", "datasource": {"type": DATASOURCE_TYPE, "uid": DATASOURCE_UID},
        "type": "json", "source": "url", "parser": "jq-backend",
        "url": API_URL + url, "url_options": {"method": "GET"},
        "format": "timeseries" if series else "table", "root_selector": selector,
        "columns": [],
    }
    if series:
        target["columns"] = [
            {"selector": "ts", "text": "Time", "type": "timestamp"},
            {"selector": "file_count", "text": "Files changed", "type": "number"},
        ]
    return target


def dashboard():
    ds = {"type": DATASOURCE_TYPE, "uid": DATASOURCE_UID}
    timestamps = {
        "Snapshots & freshness": ["latest_at"],
        "Change-rate status": ["latest_ts"],
        "Alerts & policy match": ["detected_at"],
        "Denied / blocked": ["ts"],
        "Latest restore": ["started_at", "last_ts"],
        "Backup integrity events": ["detected_at"],
    }
    definitions = [
        ("Snapshots & freshness", "/api/snapshots",
         '.sources | map({vm, generations, latest_at, fresh, ok, error})', "table", 0, 0, 12, 8),
        ("Change-rate status", "/api/change-rate", ".sources", "table", 12, 0, 12, 8),
        ("File changes / 10 min", "/api/change-rate", ".samples", "timeseries", 0, 8, 24, 9),
        ("Alerts & policy match", "/api/alerts",
         '.alerts | reverse | .[:50] | map({detected_at, type, vm, policy_ref, '
         'match: (if .policy_text == .clause_text and .clause_text != null then "MATCH" else "MISMATCH" end), '
         'policy_text, clause_text, action})', "table", 0, 17, 24, 10),
        ("Denied / blocked", "/api/deny",
         '.deny | reverse | .[:50] | map({ts, source, action, src, dst, result, detail})', "table", 0, 27, 24, 9),
        ("Latest restore", "/api/restore", '[.progress]', "table", 0, 36, 24, 7),
        ("Backup integrity events", "/api/backup-events",
         '.events | reverse | .[:50] | map({detected_at, vm, snapshot_id, status, expected_files, matched_files, missing_files, changed_files, extra_files, baseline_sha256})',
         "table", 0, 43, 24, 8),
    ]
    panels = []
    for number, (title, url, selector, kind, x, y, width, height) in enumerate(definitions, 1):
        panel = {
            "id": number, "title": title, "type": kind, "datasource": ds,
            "gridPos": {"x": x, "y": y, "w": width, "h": height},
            "targets": [_target(url, selector, series=kind == "timeseries")],
        }
        if title in timestamps:
            panel["transformations"] = [{"id": "convertFieldType", "options": {
                "conversions": [{"targetField": field, "destinationType": "time"}
                                for field in timestamps[title]],
            }}]
        if kind == "timeseries":
            panel["targets"][0]["root_selector"] = '.samples | map(select(.vm == "app-01"))'
            panel["targets"][0]["columns"][1]["text"] = "app-01"
            db = _target(url, '.samples | map(select(.vm == "db-01"))', series=True)
            db["refId"] = "B"
            db["columns"][1]["text"] = "db-01"
            panel["targets"].append(db)
            panel["fieldConfig"] = {"defaults": {
                "thresholds": {"mode": "absolute", "steps": [
                    {"color": "green", "value": None}, {"color": "red", "value": 200}
                ]},
                "custom": {"drawStyle": "line", "spanNulls": False, "thresholdsStyle": {"mode": "line"}},
            }, "overrides": []}
        panels.append(panel)
    return {
        "uid": "rashomon-overview", "title": "Rashomon — Recovery & Detection",
        "tags": ["rashomon"], "timezone": "Asia/Jakarta", "refresh": "5s",
        "schemaVersion": 39, "version": 0, "editable": True, "panels": panels,
        "time": {"from": "now-1h", "to": "now"},
    }
