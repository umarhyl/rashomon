#!/usr/bin/env bash
set -euo pipefail

# T-P2-worm (gate-day, M2, P-2)
# Verifies WORM behavior on a REAL locked container.
# RED STUB: this script is intentionally non-destructive and fails until
# executed in a real gate-day environment with explicit confirmation.

echo "T-P2-worm: RED STUB - gate-day script (not a unit test)"
echo "This script will:" 
echo "  1) refuse if target container is 'worm-backups' unless RRB_ALLOW_REAL=yes AND container immutability is Locked"
echo "  2) upload a test blob (should succeed with create-only SAS)"
echo "  3) attempt overwrite (must fail)"
echo "  4) attempt delete (must fail)"
echo "It will NOT run against worm-backups by default."

if [ "${RRB_GATE_READY:-}" != "yes" ]; then
  echo "REFUSING: set RRB_GATE_READY=yes on gate day after reviewing steps." >&2
  exit 1
fi

# Safety: require explicit env
: "${RRB_CONTAINER_URL:?set RRB_CONTAINER_URL (scratch or real)}"
: "${RRB_SAS:?set RRB_SAS (create-only for upload test; separate identities for overwrite/delete checks)}"

container_name=$(printf '%s' "$RRB_CONTAINER_URL" | sed 's/[?].*$//' | awk -F/ '{print $NF}')
if [ "$container_name" = "worm-backups" ]; then
  if [ "${RRB_ALLOW_REAL:-}" != "yes" ]; then
    echo "REFUSING: worm-backups requires RRB_ALLOW_REAL=yes" >&2
    exit 1
  fi
  if [ "${RRB_WORM_LOCKED:-}" != "yes" ]; then
    echo "REFUSING: worm-backups may only be used when immutability policy is LOCKED (RRB_WORM_LOCKED=yes)" >&2
    exit 1
  fi
fi

echo "NOT IMPLEMENTED FOR LOCAL RUN. See docs/m2_d2_steps.md for gate-day procedure." >&2
exit 1
