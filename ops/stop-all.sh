#!/usr/bin/env bash
# Deallocate every project VM across the hub and peer subscriptions.
# NEVER use OS shutdown as a substitute (does not stop billing).
# Usage: ./ops/stop-all.sh [--dry-run]
set -euo pipefail

HUB_SUBSCRIPTION="${RRB_HUB_SUBSCRIPTION:-e47e2951-e971-4c5e-b4f9-a462b1ec79cf}"
PEER_SUBSCRIPTION="${RRB_PEER_SUBSCRIPTION:-39677d40-b6b8-4615-8a3e-bed00af30cfc}"
HUB_RESOURCE_GROUP="${RRB_HUB_RESOURCE_GROUP:-rrg}"
PEER_RESOURCE_GROUP="${RRB_PEER_RESOURCE_GROUP:-rrg-peer}"

# VM, subscription, resource group, and whether absence is expected.
TARGETS=(
  "fw-01|$HUB_SUBSCRIPTION|$HUB_RESOURCE_GROUP|no"
  "app-01|$HUB_SUBSCRIPTION|$HUB_RESOURCE_GROUP|no"
  "db-01|$HUB_SUBSCRIPTION|$HUB_RESOURCE_GROUP|no"
  "bkup-01|$PEER_SUBSCRIPTION|$PEER_RESOURCE_GROUP|no"
  "mgmt-01|$PEER_SUBSCRIPTION|$PEER_RESOURCE_GROUP|no"
  "restore-01|$PEER_SUBSCRIPTION|$PEER_RESOURCE_GROUP|yes"
)

DRY_RUN=false
if [[ $# -gt 1 ]]; then
  echo "usage: $0 [--dry-run]" >&2
  exit 2
fi
case "${1:-}" in
  "") ;;
  --dry-run) DRY_RUN=true ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

if ! $DRY_RUN && ! command -v az >/dev/null 2>&1; then
  echo "error: Azure CLI (az) is required" >&2
  exit 127
fi

failures=0
for target in "${TARGETS[@]}"; do
  IFS='|' read -r vm subscription resource_group optional <<< "$target"

  if $DRY_RUN; then
    printf '[dry-run] az vm deallocate --subscription %s --resource-group %s --name %s\n' \
      "$subscription" "$resource_group" "$vm"
    continue
  fi

  state=$(az vm list --show-details \
    --subscription "$subscription" \
    --resource-group "$resource_group" \
    --query "[?name=='$vm'].powerState | [0]" \
    --output tsv) || {
      echo "error: unable to query $vm in $subscription/$resource_group" >&2
      failures=$((failures + 1))
      continue
    }

  if [[ -z "$state" ]]; then
    if [[ "$optional" == "yes" ]]; then
      echo "skip: $vm is not provisioned (optional per-drill VM)"
    else
      echo "error: required VM $vm not found in $subscription/$resource_group" >&2
      failures=$((failures + 1))
    fi
    continue
  fi

  if [[ "$state" == *deallocated* ]]; then
    echo "already deallocated: $vm"
    continue
  fi

  echo "deallocating: $vm ($state)"
  if ! az vm deallocate \
    --subscription "$subscription" \
    --resource-group "$resource_group" \
    --name "$vm" \
    --only-show-errors; then
    echo "error: failed to deallocate $vm" >&2
    failures=$((failures + 1))
  fi
done

if (( failures > 0 )); then
  echo "failed to deallocate $failures VM(s)" >&2
  exit 1
fi

$DRY_RUN || echo "done — all present VMs deallocated; disks remain"
