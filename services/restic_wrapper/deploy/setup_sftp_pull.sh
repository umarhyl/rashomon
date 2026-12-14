#!/usr/bin/env bash
set -euo pipefail

# Idempotent setup for restricted pull account on app-01/db-01 (M2, P-1/P-3).
# Run as root. Keeps existing SSH session open before reload.

usage() {
  cat >&2 <<'EOF'
Usage: setup_sftp_pull.sh --source-dir DIR [--source-dir DIR ...] --authorized-keys-file FILE [--user sftp-pull] [--chroot /srv/sftp]
  --source-dir           Absolute path of a watched tree to bind-mount read-only under chroot.
  --authorized-keys-file File containing the (single) restrict+from=+internal-sftp line (template filled).
EOF
  exit 2
}

USER_NAME="sftp-pull"
CHROOT="/srv/sftp"
SRC_DIRS=()
AUTH_KEYS_FILE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --source-dir) SRC_DIRS+=("$2"); shift 2;;
    --authorized-keys-file) AUTH_KEYS_FILE="$2"; shift 2;;
    --user) USER_NAME="$2"; shift 2;;
    --chroot) CHROOT="$2"; shift 2;;
    -h|--help) usage;;
    *) echo "unknown arg: $1" >&2; usage;;
  esac
done

[ ${#SRC_DIRS[@]} -gt 0 ] || { echo "at least one --source-dir required" >&2; usage; }
[ -n "$AUTH_KEYS_FILE" ] || { echo "--authorized-keys-file required" >&2; usage; }
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }

echo "WARNING: keep a second SSH session open before sshd reload." >&2

# user
if ! id "$USER_NAME" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/${USER_NAME}" --shell /usr/sbin/nologin "$USER_NAME"
fi
usermod -s /usr/sbin/nologin "$USER_NAME"

# chroot must be root-owned and not writable by user
mkdir -p "$CHROOT"
chown root:root "$CHROOT"
chmod 0755 "$CHROOT"

# authorized_keys
install -d -o root -g root -m 0755 "$CHROOT/.ssh"
install -o root -g root -m 0644 "$AUTH_KEYS_FILE" "$CHROOT/.ssh/authorized_keys"

# bind mounts (read-only)
for src in "${SRC_DIRS[@]}"; do
  [ -d "$src" ] || { echo "source dir missing: $src" >&2; exit 1; }
  name=$(basename "$src")
  dest="$CHROOT/$name"
  mkdir -p "$dest"
  if ! mountpoint -q "$dest"; then
    mount --bind "$src" "$dest"
  fi
  mount -o remount,bind,ro "$dest"
  # persist in fstab if not present
  fstab_line="$src $dest none bind,ro 0 0"
  if ! grep -Fqx "$fstab_line" /etc/fstab; then
    echo "$fstab_line" >> /etc/fstab
  fi
done

# sshd config
install -o root -g root -m 0644 "$(dirname "$0")/sshd_rrb.conf" /etc/ssh/sshd_config.d/rrb.conf

sshd -t
echo "sshd config OK; reloading sshd..."
systemctl reload ssh || systemctl reload sshd
echo "setup_sftp_pull: done"
