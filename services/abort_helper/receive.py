"""Fixed SSH command for the app-01 and bkup-01 P-5c gates."""
import os
from pathlib import Path
import socket
import stat
import subprocess

FLAG = Path("/srv/agent/ABORT")
UNIT = "restic-backup.service"


def _mark():
    try:
        FLAG.touch(exist_ok=False)
    except FileExistsError:
        if not stat.S_ISREG(FLAG.lstat().st_mode):
            raise


def _quarantine():
    try:
        subprocess.check_output(["/usr/bin/systemctl", "stop", "--no-ask-password", UNIT])
    finally:
        subprocess.check_output(["/usr/bin/systemctl", "mask", "--runtime", "--no-ask-password", UNIT])
    state = subprocess.check_output([
        "/usr/bin/systemctl", "show", "-p", "LoadState", "-p", "ActiveState", UNIT,
    ], text=True)
    if not {"LoadState=masked", "ActiveState=inactive"}.issubset(state.splitlines()):
        raise RuntimeError(f"{UNIT} must be inactive and masked")


def main():
    host = socket.gethostname()
    if host not in {"app-01", "bkup-01"} or os.environ.get("SSH_ORIGINAL_COMMAND") != "abort":
        raise PermissionError("Unexpected abort request")
    try:
        _mark()
    finally:
        if host == "bkup-01":
            _quarantine()


if __name__ == "__main__":
    main()
