"""M4 change-rate consumer tests (P-5a, P-5b, P-7).

Covers puller ingest from the M3 spool and Flask delivery of a schema-valid
continuous series, including staleness when samples stop arriving.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema
import pytest

from lib.wire import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


def _schema() -> dict:
    return json.loads((ROOT / "schemas" / "change_rate.json").read_text(encoding="utf-8"))


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sample(ts: str, count: int) -> dict:
    return {
        "schema": "change-rate/1",
        "vm": "app-01",
        "watched_tree": "/srv/pubfiles",
        "ts": ts,
        "window_s": 600,
        "file_count": count,
    }


def _write_samples(root: Path, samples: list[dict]) -> None:
    dest = root / "change-rate"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "change-rate.jsonl").write_text(
        "".join(json.dumps(record) + "\n" for record in samples),
        encoding="utf-8",
    )


def test_puller_ingests_validates_dedupes_and_sorts_change_rate(tmp_path):
    from dash.puller import ingest_local

    m3 = tmp_path / "rrb-m3"
    m3.mkdir()
    samples = [
        json.loads(line)
        for line in (FIX / "change-rate" / "change-rate.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    out_of_order = [samples[2], samples[0], samples[1], samples[0], samples[2]]
    payload = "".join(json.dumps(row) + "\n" for row in out_of_order)
    payload += json.dumps({"schema": "change-rate/1", "vm": "app-01"}) + "\n"
    payload += json.dumps({**samples[0], "window_s": 30}) + "\n"
    (m3 / "change-rate.jsonl").write_text(payload, encoding="utf-8")
    with (m3 / "change-rate.jsonl").open("ab") as stream:
        stream.write(b'{"schema":"change-rate/1","vm":"app-01","watched_tree":"/srv/pub')

    dest = tmp_path / "rrb"
    ingest_local(m3, dest)
    ingest_local(m3, dest)

    published = read_jsonl(dest / "change-rate" / "change-rate.jsonl")
    assert published == samples[:3]
    for record in published:
        jsonschema.validate(record, _schema(), format_checker=jsonschema.FormatChecker())


def test_puller_tolerates_missing_change_rate_spool(tmp_path):
    from dash.puller import ingest_local

    m3 = tmp_path / "rrb-m3"
    m3.mkdir()
    dest = tmp_path / "rrb"
    ingest_local(m3, dest)
    assert not (dest / "change-rate" / "change-rate.jsonl").exists()


@pytest.mark.parametrize("ts", ["not-a-date", "2026-12-17T00:00:00", "2026-20-01T00:00:00Z"])
def test_invalid_timestamps_are_rejected(ts):
    from dash.puller import valid_record
    assert not valid_record(_sample(ts, 1), "change_rate.json")


def test_cache_and_api_limit_history_without_touching_source(tmp_path):
    from dash.puller import ingest_local
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    samples = [_sample(_utc(now - timedelta(seconds=30 * i)), i) for i in range(150)]
    m3 = tmp_path / "m3"
    m3.mkdir()
    source = m3 / "change-rate.jsonl"
    source.write_text("".join(json.dumps(r) + "\n" for r in samples), encoding="utf-8")
    root = tmp_path / "rrb"
    ingest_local(m3, root)
    ingest_local(m3, root)
    cached = read_jsonl(root / "change-rate" / "change-rate.jsonl")
    assert len(cached) == 120
    assert len(source.read_text().splitlines()) == 150
    change = create_app(root).test_client().get("/api/change-rate").get_json()
    assert len(change["samples"]) == 120
    assert change["latest"]["ts"] == _utc(now)


def test_api_serves_fresh_change_rate_series(tmp_path):
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    samples = [
        _sample(_utc(now - timedelta(seconds=60)), 4),
        _sample(_utc(now - timedelta(seconds=30)), 264),
        _sample(_utc(now), 264),
    ]
    root = tmp_path / "rrb"
    _write_samples(root, samples)

    client = create_app(root).test_client()
    state = client.get("/api/state").get_json()
    change = state["change_rate"]

    assert change["available"] is True
    assert change["stale"] is False
    assert change["threshold_files"] == 200
    assert change["window_s"] == 600
    assert change["samples"] == samples
    assert change["latest"] == samples[-1]
    assert change["file_count"] == 264
    assert change["reason"] is None
    assert change["age_seconds"] <= 5
    assert client.get("/api/change-rate").get_json() == change


def test_api_marks_old_change_rate_samples_stale(tmp_path):
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    old = _sample(_utc(now - timedelta(seconds=600)), 7)
    root = tmp_path / "rrb"
    _write_samples(root, [old])

    change = create_app(root).test_client().get("/api/change-rate").get_json()
    assert change["available"] is True
    assert change["stale"] is True
    assert change["reason"]
    assert change["samples"] == [old]
    assert change["age_seconds"] >= 600


def test_api_exposes_observation_coverage(tmp_path):
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    _write_samples(tmp_path, [{**_sample(_utc(now), 3), "observed_s": 30}])
    change = create_app(tmp_path).test_client().get("/api/change-rate").get_json()
    assert change["observed_s"] == 30


def test_api_reports_each_host_freshness_independently(tmp_path):
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    app = _sample(_utc(now - timedelta(seconds=180)), 1)
    db = {**_sample(_utc(now), 2), "vm": "db-01", "watched_tree": "/srv/dbdumps"}
    _write_samples(tmp_path, [app, db])
    result = create_app(tmp_path).test_client().get("/api/change-rate").get_json()
    sources = {source["vm"]: source for source in result["sources"]}
    assert sources["app-01"]["stale"] is True
    assert sources["db-01"]["stale"] is False
    assert sources["app-01"]["file_count"] == 1
    assert sources["db-01"]["file_count"] == 2


def test_api_skips_invalid_change_rate_records_and_reports_unavailable(tmp_path):
    from dash.app import create_app

    now = datetime.now(timezone.utc).replace(microsecond=0)
    valid = _sample(_utc(now), 11)
    root = tmp_path / "rrb"
    _write_samples(
        root,
        [valid, {"schema": "change-rate/1", "vm": "app-01"}, {**valid, "window_s": 30}],
    )
    change = create_app(root).test_client().get("/api/state").get_json()["change_rate"]
    assert change["samples"] == [valid]
    assert change["available"] is True

    empty = tmp_path / "empty"
    empty.mkdir()
    missing = create_app(empty).test_client().get("/api/state").get_json()["change_rate"]
    assert missing["available"] is False
    assert missing["samples"] == []
    assert missing["threshold_files"] == 200
    assert missing["window_s"] == 600
    assert missing["reason"]
