"""Convert proven denial records into policy-backed evaluator alerts."""
from datetime import datetime, timezone

from lib.policy_render import render
from lib.wire import append_jsonl, read_jsonl


def publish(source, output):
    if not source.exists():
        return
    seen = {row.get("trigger") for row in read_jsonl(output)} if output.exists() else set()
    for row in read_jsonl(source):
        if row["source"] == "fw" and row["card"] == "S4":
            kind = "fw-drop"
        elif (row["source"] in {"storage-blob", "activity-log"} and row["card"] == "S2"
              and row["action"] in {"DeleteBlob", "DeleteContainer"}):
            kind = "blob-delete-attempt"
        else:
            continue
        trigger = f"deny:{row['source']}:{row['detail']}"
        if trigger in seen:
            continue
        policy_text = render("P-5a", kind)
        if not policy_text.strip() or policy_text.strip().startswith("PENDING"):
            raise RuntimeError("Unfinished alert policy")
        alert = {
            "schema": "alert/1", "type": kind, "vm": "mgmt-01",
            "watched_tree": row["dst"], "detected_at": datetime.now(timezone.utc).isoformat(),
            "window_s": 0, "file_count": 0, "trigger": trigger, "policy_ref": "P-5a",
            "policy_text": policy_text, "action": "alert-only", "event_count": 1,
            "cooldown_until": None,
        }
        append_jsonl(output, alert)
        seen.add(trigger)
