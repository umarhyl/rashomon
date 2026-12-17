import json
from pathlib import Path

import jsonschema
import pytest

from lib.wire import append_jsonl, read_jsonl


def denial(source="fw", card="S4", action="TCP_SYN_PROD_TO_BKUP", detail="cursor-1"):
    return {"schema": "deny/1", "source": source, "card": card,
            "ts": "2026-12-15T10:00:00Z", "result": "DENIED",
            "src": "10.11.10.5", "dst": "10.12.30.5:22",
            "action": action, "detail": detail}


def test_publish_alerts_is_schema_valid_and_deduplicated(tmp_path, monkeypatch):
    from services import deny_alerts

    monkeypatch.setattr(deny_alerts, "render", lambda ref, kind: "signed policy")
    source = tmp_path / "fw.jsonl"
    output = tmp_path / "fw-alerts.jsonl"
    append_jsonl(source, denial())
    deny_alerts.publish(source, output)
    deny_alerts.publish(source, output)
    alert, = read_jsonl(output)
    jsonschema.validate(alert, json.loads(Path("schemas/alert_record.json").read_bytes()))
    assert alert["type"] == "fw-drop"
    assert alert["policy_text"] == "signed policy"
    assert alert["action"] == "alert-only"


def test_only_deletions_trigger_blob_alerts(tmp_path, monkeypatch):
    from services import deny_alerts

    monkeypatch.setattr(deny_alerts, "render", lambda ref, kind: "signed policy")
    source = tmp_path / "azure.jsonl"
    output = tmp_path / "azure-alerts.jsonl"
    append_jsonl(source, denial("storage-blob", "S2", "PutBlob", "write"))
    append_jsonl(source, denial("storage-blob", "S4", "GetBlob", "read"))
    append_jsonl(source, denial("storage-blob", "S2", "DeleteBlob", "delete"))
    deny_alerts.publish(source, output)
    alert, = read_jsonl(output)
    assert alert["type"] == "blob-delete-attempt"
    assert alert["trigger"].endswith("delete")


def test_publish_retries_after_failure_and_rejects_placeholder(tmp_path, monkeypatch):
    from services import deny_alerts

    source = tmp_path / "fw.jsonl"
    output = tmp_path / "fw-alerts.jsonl"
    append_jsonl(source, denial())
    monkeypatch.setattr(deny_alerts, "render", lambda *_: "PENDING D0")
    with pytest.raises(RuntimeError, match="policy"):
        deny_alerts.publish(source, output)
    assert not output.exists()
    monkeypatch.setattr(deny_alerts, "render", lambda *_: "signed policy")
    deny_alerts.publish(source, output)
    assert len(read_jsonl(output)) == 1


def test_publish_ignores_incomplete_last_line(tmp_path, monkeypatch):
    from services import deny_alerts

    monkeypatch.setattr(deny_alerts, "render", lambda *_: "signed policy")
    source = tmp_path / "fw.jsonl"
    output = tmp_path / "fw-alerts.jsonl"
    append_jsonl(source, denial())
    with source.open("ab") as f:
        f.write(b'{"schema":')
    deny_alerts.publish(source, output)
    assert len(read_jsonl(output)) == 1


def test_publish_retries_when_alert_write_fails(tmp_path, monkeypatch):
    from services import deny_alerts

    source = tmp_path / "fw.jsonl"
    output = tmp_path / "alerts.jsonl"
    append_jsonl(source, denial())
    monkeypatch.setattr(deny_alerts, "render", lambda *_: "signed policy")
    real_append = deny_alerts.append_jsonl
    monkeypatch.setattr(deny_alerts, "append_jsonl",
                        lambda *_: (_ for _ in ()).throw(OSError("disk error")))
    with pytest.raises(OSError):
        deny_alerts.publish(source, output)
    monkeypatch.setattr(deny_alerts, "append_jsonl", real_append)
    deny_alerts.publish(source, output)
    assert len(read_jsonl(output)) == 1


def test_evaluator_publishes_denials_after_containment(tmp_path, monkeypatch):
    from services import deny_alerts
    from services.evaluator import pull

    output = tmp_path / "alerts.jsonl"
    append_jsonl(tmp_path / "fw.jsonl", denial())
    monkeypatch.setattr(pull, "render", lambda *_: "signed policy")
    monkeypatch.setattr(deny_alerts, "render", lambda *_: "signed policy")
    monkeypatch.setattr(pull, "poll", lambda ev: {"type": "sensor-offline",
                                                   "action": "abort+quarantine"}
                        if ev.vm == "app-01" else None)
    calls = []
    monkeypatch.setattr(pull, "deliver", lambda *_: calls.append("abort"))
    monkeypatch.setattr(pull.time, "sleep", lambda *_: (_ for _ in ()).throw(StopIteration))
    with pytest.raises(StopIteration):
        pull.run(output)
    assert calls == ["abort"]
    assert [row["type"] for row in read_jsonl(output)] == ["sensor-offline", "fw-drop"]
