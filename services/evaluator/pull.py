"""Run on mgmt-01 with a dedicated, forced-command SSH listing account."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from lib.policy_render import render
from lib.wire import append_jsonl
from services.abort_helper import deliver
from services.deny_alerts import publish
from services.evaluator import Evaluator, _utc


def parse_listing(data: bytes) -> dict:
    # GNU find -printf '%P\0%T@\0%s\0' preserves newlines in filenames.
    *fields, tail = data.split(b"\0")
    if tail or len(fields) % 3:
        raise ValueError("incomplete listing")
    listing = {}
    for i in range(0, len(fields), 3):
        name, stamp, size = fields[i:i + 3]
        path = name.decode(errors="surrogateescape")
        if (not path or path in listing or not re.fullmatch(rb"-?\d+(\.\d+)?", stamp)
                or not size.isdigit()):
            raise ValueError("invalid listing")
        listing[path] = (stamp, int(size))
    return listing


def poll(ev: Evaluator):
    try:
        data = subprocess.check_output([
            "ssh", "-F", "/etc/rrb/ssh_config", "-T", "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "IdentitiesOnly=yes",
            "rrb-app-listing", "listing",
        ], timeout=15, stdin=subprocess.DEVNULL)
        listing = parse_listing(data)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        ev.change_rate = None
        ev.observed_since = None
        return {
            "schema": "alert/1", "type": "sensor-offline", "vm": ev.vm,
            "watched_tree": ev.watched_tree, "detected_at": _utc(time.time()),
            "window_s": 30, "file_count": 0, "trigger": type(error).__name__,
            "policy_ref": "P-5c", "policy_text": render("P-5c", "sensor-offline"),
            "action": "abort+quarantine", "event_count": 1, "cooldown_until": None,
        }
    return ev.observe(listing, time.time())


def run(output=None):
    pending = None
    if output is not None:
        pending = Path(output).with_name("abort.pending")
        for ref, kind in (("P-5a", "mass-change"), ("P-5c", "sensor-offline")):
            body = render(ref, kind).strip()
            if not body or body.startswith("PENDING"):
                raise RuntimeError(f"Unfinished alert policy for {kind}")
    evaluator = Evaluator("app-01", "/srv/pubfiles")
    offline = False
    while True:
        start = time.monotonic()
        alert = poll(evaluator)
        failed = alert is not None and alert["type"] == "sensor-offline"
        if failed and offline:
            alert = None
        if pending is None:
            if alert:
                print(json.dumps(alert), flush=True)
        else:
            abort = alert and alert.get("action") == "abort+quarantine"
            try:
                if abort:
                    pending.touch()
                if alert:
                    append_jsonl(output, alert)
            finally:
                # A failed alert write must not suppress containment.
                if abort or pending.exists():
                    deliver(pending)
            if evaluator.change_rate is not None:
                try:
                    append_jsonl(Path(output).with_name("change-rate.jsonl"), evaluator.change_rate)
                except OSError as error:
                    print(f"change-rate publish failed: {error}", file=sys.stderr, flush=True)
            for name in ("fw.jsonl", "azure.jsonl"):
                publish(Path(output).with_name(name), Path(output))
        offline = failed
        time.sleep(max(0, 30 - (time.monotonic() - start)))


if __name__ == "__main__":
    run(*sys.argv[1:])
