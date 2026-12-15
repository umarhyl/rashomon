"""Collect a read-only export into a private spool for the dashboard puller."""
import json
from pathlib import Path
import subprocess
import sys

from lib.wire import append_jsonl, read_jsonl
from services.poller_fwjournald import deny_rows


def pull(output: Path):
    data = subprocess.check_output([
        "ssh", "-F", "/etc/rrb/ssh_config", "-T", "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes", "-o", "IdentitiesOnly=yes",
        "rrb-fw-journal", "journal",
    ], timeout=15, stdin=subprocess.DEVNULL)
    seen = {row["detail"] for row in read_jsonl(output)} if output.exists() else set()
    for row in deny_rows(json.loads(line) for line in data.splitlines()):
        if row["detail"] not in seen:
            append_jsonl(output, row)
            seen.add(row["detail"])


if __name__ == "__main__":
    pull(Path(sys.argv[1]))
