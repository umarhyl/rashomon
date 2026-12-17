from grafana.integration import dashboard, datasource


def test_datasource_pins_local_api_and_validates_tls():
    ds = datasource("test-ca-certificate")
    assert ds["type"] == "yesoreyeram-infinity-datasource"
    assert ds["jsonData"]["allowedHosts"] == ["https://127.0.0.1:8443"]
    assert ds["jsonData"]["tlsAuthWithCACert"] is True
    assert ds["jsonData"]["tlsSkipVerify"] is False
    assert ds["secureJsonData"]["tlsCACert"] == "test-ca-certificate"


def test_dashboard_queries_all_existing_contracts_and_policy_comparison():
    result = dashboard()
    panels = result["panels"]
    queries = [target for panel in panels for target in panel.get("targets", [])]
    assert {q["url"].removeprefix("https://127.0.0.1:8443") for q in queries} == {
        "/api/snapshots", "/api/change-rate", "/api/alerts", "/api/deny", "/api/restore", "/api/backup-events"
    }
    assert all(q["parser"] == "jq-backend" and q["source"] == "url" for q in queries)
    alert = next(q for q in queries if q["url"].endswith("/api/alerts"))
    assert ".policy_text == .clause_text" in alert["root_selector"]
    change = next(p for p in panels if p["type"] == "timeseries")
    assert {q["refId"] for q in change["targets"]} == {"A", "B"}
    assert any('db-01' in q["root_selector"] for q in change["targets"])
    assert change["fieldConfig"]["defaults"]["thresholds"]["steps"][1]["value"] == 200
    assert result["refresh"] == "5s"


def test_tables_render_timestamps_in_jakarta_time():
    result = dashboard()
    assert result["timezone"] == "Asia/Jakarta"
    expected = {
        "Snapshots & freshness": {"latest_at"},
        "Change-rate status": {"latest_ts"},
        "Alerts & policy match": {"detected_at"},
        "Denied / blocked": {"ts"},
        "Latest restore": {"started_at", "last_ts"},
        "Backup integrity events": {"detected_at"},
    }
    for panel in result["panels"]:
        if panel["title"] in expected:
            transform = next(t for t in panel["transformations"] if t["id"] == "convertFieldType")
            conversions = transform["options"]["conversions"]
            assert {c["targetField"] for c in conversions if c["destinationType"] == "time"} == expected[panel["title"]]
