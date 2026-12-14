#!/usr/bin/env bash
set -euo pipefail

# T-P3-leastpriv (gate-day, M2, P-3)
# Verifies least-privilege properties for the backup identity and pull account.
# RED STUB: refuses to run until gate day.

echo "T-P3-leastpriv: RED STUB - gate-day script (not a unit test)"
echo "This script will:" 
echo "  1) run tools/sas_check.sh check-sas for the copy SAS (must be sp=c, sr=c, short TTL)"
echo "  2) verify sftp-pull account has no shell / no port forwarding / chroot+sftp only"
echo "  3) verify no prod credential reaches backup resources"

if [ "${RRB_GATE_READY:-}" != "yes" ]; then
  echo "REFUSING: set RRB_GATE_READY=yes on gate day after reviewing steps." >&2
  exit 1
fi

# local check we can do without touching infra: validate SAS if provided
if [ -n "${RRB_SAS_ENV_NAME:-}" ]; then
  ./tools/sas_check.sh check-sas --sas-env "$RRB_SAS_ENV_NAME" --max-ttl-seconds "${RRB_SAS_MAX_TTL_SECONDS:-3600}"
else
  echo "RRB_SAS_ENV_NAME not set; skipping SAS check" >&2
fi

echo "NOT IMPLEMENTED FOR REMOTE ACCOUNT CHECKS. See docs/m2_d2_steps.md." >&2
exit 1
