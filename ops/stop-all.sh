#!/usr/bin/env bash
# stop-all.sh — deallocate every project VM (billing stops; disks persist).
# M6 owns. NEVER use OS shutdown as a substitute (does not stop billing).
# Usage: ./ops/stop-all.sh [--dry-run]
set -euo pipefail

RG="${RRB_RESOURCE_GROUP:-rrg}"
# VM list must match docs/runtime_manifest.md
VMS=(fw-01 app-01 db-01 bkup-01 mgmt-01)
# restore VMs are deallocated per-drill; add manually if running:
# VMS+=(restore-01)

DRY_RUN=false
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=true

for vm in "${VMS[@]}"; do
  if $DRY_RUN; then
    echo "[dry-run] would deallocate: $vm"
  else
    echo "deallocating: $vm"
    az vm deallocate -g "$RG" -n "$vm" --no-wait
  fi
done

$DRY_RUN || echo "done — compute billing stopped, disks remain"
