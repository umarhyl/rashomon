#!/usr/bin/env bash
set -euo pipefail

# T-P1-pull-only (gate-day, M2/M1, P-1)
# Verifies pull-only model: bkup can pull; prod cannot push to bkup.
# RED STUB until run on real hosts.

echo "T-P1-pull-only: gate-day script"
echo "RUN ON: bkup-01 and app-01/db-01 as indicated below."

if [ "${RRB_GATE_READY:-}" != "yes" ]; then
  echo "REFUSING: set RRB_GATE_READY=yes on gate day after reviewing steps." >&2
  exit 1
fi

cat <<'STEPS'
Step A (RUN ON bkup-01): pull succeeds (read-only)
  sshfs -o ro,IdentityFile=/etc/rrb/keys/sftp_pull_ed25519,StrictHostKeyChecking=yes <sftp-pull@PROD>:/ /mnt/pull/app-01
  mountpoint -q /mnt/pull/app-01 && echo OK_MOUNT

Step B (RUN ON app-01): push toward bkup-01 must be refused/timeout
  # Expect timeout/refusal; no credential exists on prod for bkup.
  ssh -o BatchMode=yes -o ConnectTimeout=5 backupops@BKUP01 'echo should-not-work' && exit 1 || echo OK_NO_PUSH

Step C (RUN ON fw-01): verify drop counter increments for prod->bkup
  sudo nft list chain inet fw forward | grep 'PROD->BKUP DENY'

Record outputs as evidence. Do not store secrets.
STEPS

exit 1
