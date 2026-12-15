"""Read Azure control-plane and Blob data-plane denials into one private spool."""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from lib.wire import append_jsonl, read_jsonl

DELETE_CONTAINER = "Microsoft.Storage/storageAccounts/blobServices/containers/delete"
LOG_API = "https://api.loganalytics.io"
BLOB_QUERY = """
StorageBlobLogs
| where TimeGenerated > ago(1h) and AccountName == 'strrbhub'
| where StatusCode in ('403', '409')
| extend Path = strcat('/', trim_start(@'^/', tostring(parse_url(Uri).Path)))
| where Path == '/worm-backups' or Path startswith_cs '/worm-backups/'
| project TimeGenerated, CorrelationId, OperationName, StatusCode, StatusText,
          RequesterObjectId, CallerIpAddress, Path
"""


def _row(source, card, src, dst, action, detail):
    return {
        "schema": "deny/1", "source": source, "card": card,
        "ts": datetime.now(timezone.utc).isoformat(), "result": "DENIED",
        "src": src or "unknown", "dst": dst, "action": action, "detail": detail,
    }


def activity_row(event, container):
    if (event["resourceId"].casefold() != container.casefold()
            or event["operationName"]["value"].casefold() != DELETE_CONTAINER.casefold()
            or event["status"]["value"] != "Failed"
            or (event.get("subStatus") or {}).get("value") != "Forbidden"):
        return None
    return _row("activity-log", "S2", event.get("caller"), "worm-backups",
                "DeleteContainer", f"ARM 403 {event['eventDataId']}")


def blob_row(event):
    path = event["Path"].partition("?")[0]
    if path != "/worm-backups" and not path.startswith("/worm-backups/"):
        return None
    operation = event["OperationName"]
    code = event["StatusCode"]
    immutable = code == "409" and event["StatusText"] in {
        "BlobImmutableDueToPolicy", "ContainerImmutableDueToPolicy",
        "BlobImmutableDueToLegalHold", "ContainerImmutableDueToLegalHold",
    }
    if code != "403" and not immutable:
        return None
    if operation in {"DeleteBlob", "DeleteContainer", "PutBlob", "PutBlockList", "CopyBlob"}:
        card = "S2"
    elif operation in {"ListBlobs", "GetBlob", "GetBlobProperties"} and code == "403":
        card = "S4"
    else:
        return None
    src = event.get("RequesterObjectId") or event.get("CallerIpAddress")
    detail = f"Blob {code} {event['TimeGenerated']} {event['CorrelationId']} {operation}"
    return _row("storage-blob", card, src, path[1:], operation, detail)


def _blob_records(response):
    if response.get("error") or not response.get("tables"):
        raise ValueError("Missing or partial Log Analytics result")
    table = response["tables"][0]
    columns = [c["name"] for c in table["columns"]]
    return [dict(zip(columns, row, strict=True)) for row in table["rows"]]


def pull(output: Path, container: str, workspace: str | None):
    parts = container.strip("/").split("/")
    if (len(parts) != 12 or parts[0].lower() != "subscriptions"
            or parts[2].lower() != "resourcegroups"
            or "/".join(parts[4:]).lower() !=
            "providers/microsoft.storage/storageaccounts/strrbhub/blobservices/default/containers/worm-backups"):
        raise ValueError("Expected the full strrbhub/worm-backups container resource ID")
    subscription = str(UUID(parts[1]))
    queries = {
        "activity-log": ["monitor", "activity-log", "list", "--resource-id", container, "--offset", "1h",
                         "--status", "Failed", "--max-events", "1000", "--subscription", subscription],
    }
    if workspace is None:
        print("Activity Log only. StorageBlobLogs disabled because RRB_WORKSPACE_ID is unset.",
              file=sys.stderr)
    else:
        queries["log-analytics"] = [
            "rest", "--method", "post", "--resource", LOG_API,
            "--uri", f"{LOG_API}/v1/workspaces/{UUID(workspace)}/query",
            "--headers", "Content-Type=application/json", "--body", json.dumps({"query": BLOB_QUERY}),
        ]
    seen = {row["detail"] for row in read_jsonl(output)} if output.exists() else set()
    failures = []
    for source, args in queries.items():
        try:
            data = subprocess.check_output(
                ["az", *args, "--only-show-errors", "-o", "json"],
                timeout=15, stdin=subprocess.DEVNULL,
            )
            records = json.loads(data)
            if source == "log-analytics":
                records = _blob_records(records)
            if not isinstance(records, list):
                raise ValueError("Expected an Azure CLI result array")
            for event in records:
                row = activity_row(event, container) if source == "activity-log" else blob_row(event)
                if row and row["detail"] not in seen:
                    append_jsonl(output, row)
                    seen.add(row["detail"])
        except (subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as exc:
            failures.append(f"{source} ({type(exc).__name__})")
    if failures:
        raise RuntimeError("Azure collection failed for " + ", ".join(failures))
