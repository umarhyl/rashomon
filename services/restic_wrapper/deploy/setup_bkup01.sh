#!/usr/bin/env bash
set -euo pipefail

# bkup-01 bootstrap helper (M2). Run as root on bkup-01.
# - Generates ed25519 key for sftp-pull (if absent)
# - Creates /etc/restic/<repo>.pwd files (root 0400) ONLY if absent (never overwrite)
# - Initializes restic repos (idempotent)
# - Enables timers
# - Optionally prints escrow material ONLY with --print-escrow
#
# No secrets are echoed by default.

usage() {
  cat >&2 <<'EOF'
Usage: setup_bkup01.sh [--config /etc/rrb/restic-wrapper.conf] [--print-escrow]
EOF
  exit 2
}

CONFIG="/etc/rrb/restic-wrapper.conf"
PRINT_ESCROW="no"
while [ $# -gt 0 ]; do
  case "$1" in
    --config) CONFIG="$2"; shift 2;;
    --print-escrow) PRINT_ESCROW="yes"; shift 1;;
    -h|--help) usage;;
    *) echo "unknown arg: $1" >&2; usage;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
command -v restic >/dev/null || { echo "restic not installed" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 not installed" >&2; exit 1; }

install -d -o root -g root -m 0700 /etc/rrb/keys
KEY="/etc/rrb/keys/sftp_pull_ed25519"
if [ ! -f "$KEY" ]; then
  ssh-keygen -t ed25519 -N "" -C "sftp-pull@bkup-01" -f "$KEY" >/dev/null
  chmod 0600 "$KEY"
  chmod 0644 "${KEY}.pub"
  echo "generated key: $KEY (pub: ${KEY}.pub)"
else
  echo "key exists: $KEY (unchanged)"
fi

# read repo/password_file pairs from config using python (no external deps)
python3 - <<'PY' "$CONFIG"
import json, os, sys, secrets, pathlib, subprocess
cfg = json.load(open(sys.argv[1]))
for b in cfg.get('batches', []):
    repo = b['repo']
    pwd = b['password_file']
    pathlib.Path(repo).mkdir(parents=True, exist_ok=True)
    pathlib.Path(os.path.dirname(pwd)).mkdir(parents=True, exist_ok=True)
    if not os.path.exists(pwd):
        # generate random password; do not print
        pathlib.Path(pwd).write_text(secrets.token_urlsafe(32) + "\n")
        os.chmod(pwd, 0o400)
        print(f"created password file: {pwd}")
    else:
        print(f"password file exists (unchanged): {pwd}")
    # init repo idempotently
    env = os.environ.copy()
    cmd = ['restic','-r',repo,'--password-file',pwd,'snapshots']
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        print(f"repo ok: {repo}")
    else:
        # try init
        r2 = subprocess.run(['restic','-r',repo,'--password-file',pwd,'init'], capture_output=True, text=True)
        if r2.returncode != 0:
            print(f"repo init failed: {repo}", file=sys.stderr)
            sys.exit(1)
        print(f"repo initialized: {repo}")
PY

# The backup service belongs under /usr/local/lib/systemd/system so a runtime
# mask takes precedence. Other unit files can remain under /etc/systemd/system.
systemctl daemon-reload
systemctl enable --now restic-backup.timer snapshots-cache.timer || true
echo "timers enabled (worm-copy.timer enable after WORM is locked)"

if [ "$PRINT_ESCROW" = "yes" ]; then
  echo "=== ESCROW MATERIAL (PRINTED ONCE, STORE OFFLINE) ==="
  echo "--- public key ---"
  cat "${KEY}.pub"
  echo "--- repo password files (paths only; contents must be escrowed securely) ---"
  python3 - <<'PY' "$CONFIG"
import json,sys
cfg=json.load(open(sys.argv[1]))
for b in cfg.get('batches', []):
    print(b['password_file'])
PY
  echo "NOTE: do not store escrow in git. Record handling in evidence register."
fi

echo "setup_bkup01: done"
