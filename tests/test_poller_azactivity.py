import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema
import pytest

from lib.wire import read_jsonl

CONTAINER = ("/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rrg/"
             "providers/Microsoft.Storage/storageAccounts/strrbhub/blobServices/default/"
             "containers/worm-backups")
WORKSPACE = "00000000-0000-0000-0000-000000000002"
ARM = {
    "resourceId": CONTAINER,
    "operationName": {"value": "Microsoft.Storage/storageAccounts/blobServices/containers/delete"},
    "status": {"value": "Failed"}, "subStatus": {"value": "Forbidden"},
    "eventDataId": "event-1", "caller": "example-operator",
}
BLOB = {
    "OperationName": "DeleteBlob", "StatusCode": "409",
    "StatusText": "BlobImmutableDueToPolicy", "CorrelationId": "request-1",
    "TimeGenerated": "2026-12-15T01:02:03Z", "CallerIpAddress": "192.0.2.10",
    "Path": "/worm-backups/restic/data", "RequesterObjectId": "",
}


def test_blob_denial_contract():
    from services.poller_azactivity import blob_row

    row = blob_row(dict(BLOB, Path=BLOB["Path"] + "?private=not-for-logs"))
    jsonschema.validate(row, json.loads(Path("schemas/deny.json").read_bytes()))
    assert (row["source"], row["card"], row["result"]) == ("storage-blob", "S2", "DENIED")
    assert row["dst"] == "worm-backups/restic/data"
    assert "private" not in str(row)
    assert "request-1" in row["detail"]
    assert blob_row(dict(BLOB, OperationName="ListBlobs", StatusCode="403"))["card"] == "S4"


def test_only_scope_and_permission_or_immutability_denials():
    from services.poller_azactivity import activity_row, blob_row

    for changes in ({"StatusCode": "202"}, {"StatusText": "LeaseIdMissing"},
                    {"Path": "/worm-backups-other/file"}, {"OperationName": "Unrelated"}):
        assert blob_row(dict(BLOB, **changes)) is None
    for changes in ({"resourceId": CONTAINER + "-other"}, {"status": {"value": "Succeeded"}},
                    {"operationName": {"value": "Microsoft.Storage/storageAccounts/delete"}},
                    {"subStatus": {"value": "InternalServerError"}}):
        assert activity_row(dict(ARM, **changes), CONTAINER) is None


def logs_response(row):
    return json.dumps({"tables": [{
        "columns": [{"name": name} for name in row],
        "rows": [list(row.values())],
    }]})


def test_overlapping_polls_and_independent_sources(tmp_path, monkeypatch):
    from services.poller_azactivity import pull

    calls = []

    def fake(args, **kwargs):
        calls.append(args)
        assert 0 < kwargs["timeout"] < 30
        if "activity-log" in args:
            assert CONTAINER in args and "--subscription" in args
            return json.dumps([ARM, ARM])
        assert args[:2] == ["az", "rest"]
        assert WORKSPACE in args[args.index("--uri") + 1]
        assert "StorageBlobLogs" in json.loads(args[args.index("--body") + 1])["query"]
        return logs_response(BLOB)

    output = tmp_path / "azure.jsonl"
    monkeypatch.setattr(subprocess, "check_output", fake)
    pull(output, CONTAINER, WORKSPACE)
    pull(output, CONTAINER, WORKSPACE)
    assert len(calls) == 4
    assert sorted(row["source"] for row in read_jsonl(output)) == ["activity-log", "storage-blob"]

    def outage(args, **kwargs):
        if "activity-log" in args:
            raise subprocess.CalledProcessError(1, args)
        return logs_response(dict(BLOB, CorrelationId="request-2"))

    monkeypatch.setattr(subprocess, "check_output", outage)
    with pytest.raises(RuntimeError, match="activity-log"):
        pull(output, CONTAINER, WORKSPACE)
    assert len(read_jsonl(output)) == 3


def test_partial_log_query_is_a_failed_poll(tmp_path, monkeypatch):
    from services.poller_azactivity import pull

    def partial(args, **kwargs):
        if "activity-log" in args:
            return "[]"
        return json.dumps({"error": {"code": "PartialError"}, "tables": []})

    monkeypatch.setattr(subprocess, "check_output", partial)
    with pytest.raises(RuntimeError, match="log-analytics"):
        pull(tmp_path / "azure.jsonl", CONTAINER, WORKSPACE)


def test_activity_only_reports_missing_blob_coverage(tmp_path, monkeypatch, capsys):
    from services.poller_azactivity import pull

    def activity(args, **kwargs):
        assert args[:4] == ["az", "monitor", "activity-log", "list"]
        return json.dumps([ARM])

    monkeypatch.setattr(subprocess, "check_output", activity)
    output = tmp_path / "azure.jsonl"
    pull(output, CONTAINER, None)
    assert read_jsonl(output)[0]["source"] == "activity-log"
    assert "StorageBlobLogs" in capsys.readouterr().err
    with pytest.raises(ValueError):
        pull(output, CONTAINER, "invalid")


SERVICE = CONTAINER.rsplit("/", 2)[0]
DELETE = "insights-logs-storagedelete"
DIAGNOSTIC = {
    "resourceId": SERVICE, "category": "StorageDelete", "operationName": "DeleteBlob",
    "time": "2026-12-15T07:52:24Z", "correlationId": "request-m1",
    "statusCode": 409, "statusText": "BlobImmutableDueToPolicy",
    "uri": "https://strrbhub.blob.core.windows.net/worm-backups/restic/prod-01/gen1.pack?private=omit",
    "identity": {"requester": {"objectId": "example-principal"}},
}


def test_storage_sink_late_delivery_and_repeated_polls(tmp_path, monkeypatch):
    from services.poller_azactivity import pull

    hour = datetime.now(timezone.utc) - timedelta(hours=1)
    blob = f"resourceId={SERVICE.upper()}/{hour:y=%Y/m=%m/d=%d/h=%H}/m=00/PT1H.json"
    events = [DIAGNOSTIC, dict(DIAGNOSTIC, resourceId="/other", correlationId="other"),
              dict(DIAGNOSTIC, uri=DIAGNOSTIC["uri"].replace("worm-backups", "scratch"),
                   correlationId="scratch"),
              dict(DIAGNOSTIC, statusText="LeaseIdMissing", correlationId="lease")]

    def fake(args, **kwargs):
        if "activity-log" in args:
            return "[]"
        assert args[args.index("--account-name") + 1] == "strrbdiag"
        assert args[args.index("--auth-mode") + 1] == "login"
        if args[2:4] == ["container", "list"]:
            return json.dumps([DELETE])
        assert DELETE in args
        if args[2:4] == ["blob", "list"]:
            return json.dumps([blob, blob.replace("y=", "y=1999"), "unrelated"])
        assert args[2:4] == ["blob", "download"] and blob in args
        return "\n".join(map(json.dumps, events)).encode()

    monkeypatch.setattr(subprocess, "check_output", fake)
    output = tmp_path / "azure.jsonl"
    for _ in range(2):
        pull(output, CONTAINER, None, "strrbdiag")
    row, = read_jsonl(output)
    jsonschema.validate(row, json.loads(Path("schemas/deny.json").read_bytes()))
    assert (row["card"], row["src"], row["dst"]) == (
        "S2", "example-principal", "worm-backups/restic/prod-01/gen1.pack")
    assert "request-m1" in row["detail"] and "private" not in str(row)


def test_storage_read_wrapper_and_scope():
    from services.poller_azactivity import diagnostic_records, blob_row

    event = dict(DIAGNOSTIC, category="StorageRead", operationName="GetBlob", statusCode="403",
                 identity={}, callerIpAddress="192.0.2.1")
    other = dict(event, uri=event["uri"].replace("strrbhub", "another"))
    data = json.dumps({"records": [event, other]}).encode()
    record, = diagnostic_records(data, SERVICE)
    assert blob_row(record)["card"] == "S4"
    assert blob_row(record)["src"] == "192.0.2.1"


def test_missing_storage_logs_do_not_hide_arm_denial(tmp_path, monkeypatch):
    from services.poller_azactivity import pull

    monkeypatch.setattr(subprocess, "check_output", lambda args, **kw:
                        json.dumps([ARM]) if "activity-log" in args else "[]")
    output = tmp_path / "azure.jsonl"
    with pytest.raises(RuntimeError, match="storage"):
        pull(output, CONTAINER, None, "strrbdiag")
    assert read_jsonl(output)[0]["source"] == "activity-log"


def test_storage_reports_unavailable_categories_and_empty_download(tmp_path, monkeypatch, capsys):
    from services.poller_azactivity import pull

    hour = datetime.now(timezone.utc)
    blob = f"resourceId={SERVICE}/{hour:y=%Y/m=%m/d=%d/h=%H}/m=00/PT1H.json"
    replies = iter(["[]", json.dumps([DELETE]), json.dumps([blob]), b""])
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kw: next(replies))
    with pytest.raises(RuntimeError, match="storage"):
        pull(tmp_path / "azure.jsonl", CONTAINER, None, "strrbdiag")
    assert "insights-logs-storageread" in capsys.readouterr().err
