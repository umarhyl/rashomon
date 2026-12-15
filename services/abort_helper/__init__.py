"""Deliver an evaluator decision through two fixed, restricted SSH endpoints."""
import subprocess
import sys
from pathlib import Path


def deliver(pending: Path) -> None:
    complete = True
    # Gate the wrapper even if the production host has stopped responding.
    for host in ("rrb-bkup-abort", "rrb-app-abort"):
        try:
            reply = subprocess.check_output([
                "ssh", "-F", "/etc/rrb/ssh_config", "-T", "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=yes", "-o", "IdentitiesOnly=yes",
                "-o", "ClearAllForwardings=yes", host, "abort",
            ], stdin=subprocess.DEVNULL, timeout=7)
            if reply:
                raise ValueError("unexpected output from abort endpoint")
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            complete = False
            print(f"ABORT pending on {host} ({type(error).__name__})", file=sys.stderr)
    if complete:
        pending.unlink(missing_ok=True)
        print("ABORT confirmed on bkup-01 and app-01", file=sys.stderr)
