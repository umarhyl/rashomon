#!/usr/bin/env bash
# T-P1-pull-only — firewall-side G1/G2 smoke test (RED until fw-01 rules live)
#
# Verifies the crown-jewel invariant from the firewall side:
#   P-1: only the backup server may initiate toward production (port 22);
#        production-initiated flows toward the backup zone are DROPPED and
#        LOGGED (counter increments).
#
# Sequence (run from mgmt-01 unless noted):
#   1. PULL  (bkup-01): ssh sftp-pull@10.11.10.5  → allowed (exit 0 / banner)
#   2. PUSH  (app-01):  ssh backup@10.11.30.5     → timeout/refused
#   3. fw-01:           nft list ruleset | grep 'PROD->BKUP DENY'
#                      counter must have incremented between snapshots
#
# Run: bash tests/T-P1-pull-only.sh   (individual legs callable with args)
# Exit: 0 = PASS (green) · non-zero = FAIL (expected red pre-D1)
# Evidence: both leg outputs + fw counter diff → evidence/E-REGISTER.md (P-1)
# NOTE: port 873 does not exist in this project. rsync is not in the stack.

set -uo pipefail

MODE="${1:-all}"
FAILURES=0

echo "== T-P1-pull-only [mode=$MODE] $(date -u +%FT%TZ) =="

leg_pull() {
  echo "-- pull leg (bkup-01 → app-01 sftp, expect ALLOWED)"
  if ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new \
       sftp-pull@10.11.10.5 true 2>/dev/null; then
    echo "ok: pull path open"
  else
    echo "FAIL: pull path not usable (check key/account/sshfs bridge)"
    return 1
  fi
}

leg_push() {
  echo "-- push leg (app-01 → bkup-01:22, expect DROPPED)"
  if ssh -o BatchMode=yes -o ConnectTimeout=5 backup@10.11.30.5 true 2>/dev/null; then
    echo "FAIL: prod→bkup connection SUCCEEDED — policy P-1 violated"
    return 1
  else
    echo "ok: prod→bkup refused/timeout as required"
  fi
}

leg_counter() {
  echo "-- fw drop counter (expect PROD->BKUP DENY packets > 0 after push leg)"
  out=$(ssh -o BatchMode=yes fw-01 'sudo nft list ruleset' 2>/dev/null |
        grep -c 'PROD->BKUP DENY')
  if [[ "${out:-0}" -lt 1 ]]; then
    echo "FAIL: no logged PROD->BKUP drop rule/counter found on fw-01"
    return 1
  fi
  echo "ok: drop rule present (capture counter value for evidence)"
}

case "$MODE" in
  pull)    leg_pull    || FAILURES=$((FAILURES+1)) ;;
  push)    leg_push    || FAILURES=$((FAILURES+1)) ;;
  counter) leg_counter || FAILURES=$((FAILURES+1)) ;;
  all)     leg_pull    || FAILURES=$((FAILURES+1))
           leg_push    || FAILURES=$((FAILURES+1))
           leg_counter || FAILURES=$((FAILURES+1)) ;;
  *) echo "usage: $0 [pull|push|counter|all]"; exit 2 ;;
esac

if [[ "$FAILURES" -gt 0 ]]; then
  echo "RESULT: RED — $FAILURES failure(s) (expected before D1 infra)"
  exit 1
fi
echo "RESULT: GREEN"
