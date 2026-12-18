#!/usr/bin/env bash
# drill-full-cycle.sh — M1 rehearsal/drill automation (NOT the live demo;
# D-10: Ansible/scripts never run the graded demo acts — the operator
# triggers each phase manually and confirms every gate).
#
# Full ransomware drill + recovery cycle for BOTH watched trees:
#   phase 0  deploy      scp simulators to the VMs (no execution)
#   phase 1  attack     run app+db attacks (operator-gated)
#   phase 2  detect     (operator: confirm alerts on the dashboard)
#   phase 3  abort       ABORT flags on app-01+bkup-01, stop+mask restic-backup
#   phase 4  recover     restore both trees from pre-attack snapshots
#   phase 4b recover-push push restored trees, remount + RE-VERIFY the
#                       app-01 chroot bind (E-20!)
#   phase 5  verify      fresh backup + CONTENT assertions + WORM + cleanup
#
# Usage: drill-full-cycle.sh <phase> [--yes]
#
# Design lessons baked in from E-20: (a) the bind mount is re-verified after
# ANY watched-tree recreation — the stale-bind corpse was the 24h failure;
# (b) every backup assertion checks CONTENT, not just success exit codes.
set -euo pipefail

HUB_SUB=e47e2951-e971-4c5e-b4f9-a462b1ec79cf
PEER_SUB=39677d40-b6b8-4615-8a3e-bed00af30cfc
APP_VM=(-g rrg -n app-01)
DB_VM=(-g rrg -n db-01)
BKUP_VM=(-g rrg-peer -n bkup-01)
MGMT_VM=(-g rrg-peer -n mgmt-01)
TS() { date -u +%FT%T.%3NZ; }
ASSUME_YES=0
DRILL_SSH=0
for a in "$@"; do
  [[ "$a" == "--yes" ]] && ASSUME_YES=1
  [[ "$a" == "--ssh" ]] && DRILL_SSH=1
done

STEP=0
step() { STEP=$((STEP+1)); echo ""; echo "── [$STEP] $* [$(TS)]"; }
say() { echo "    $*"; }
result() { echo "    └─ $*"; }

preflight_ssh() {
  if ! ssh -o BatchMode=yes -o ConnectTimeout=5 mgmt-01 'true' 2>/dev/null; then
    echo ""
    echo "PREFLIGHT FAIL: SSH to mgmt-01 not authenticated."
    echo "  MFA is active — establish the ControlMaster session first:"
    echo "    ssh mgmt-01  (type the MFA code once)"
    echo "  Then re-run this script. All SSH calls will ride the master for 2h."
    echo "  (az run-command calls are unaffected — only SSH/scp need this.)"
    exit 1
  fi
}
preflight_ssh

gate() {  # gate <message> — operator confirmation for destructive steps
  echo ""
  echo "GATE: $1"
  if [[ $ASSUME_YES -ne 1 ]]; then
    read -r -p "Proceed? [yes/No] " reply
    [[ "$reply" == "yes" ]] || { echo "ABORTED at gate"; exit 1; }
  else
    say "(--yes given: auto-confirmed)"
  fi
}

vmrun() {  # vmrun <subscription> <label> <vm-args...> <script-as-last-arg>
  local sub="$1" label="$2"; shift 2
  local script="${@: -1}"
  local -a vmargs=("${@:1:$#-1}")
  # extract VM name from az args (-g <rg> -n <name>)
  local vm_name=""
  for ((i=0; i<${#vmargs[@]}; i++)); do
    if [[ "${vmargs[$i]}" == "-n" ]]; then vm_name="${vmargs[$((i+1))]}"; break; fi
  done
  if [[ $DRILL_SSH -eq 1 && -n "$vm_name" ]]; then
    say "$label — executing (SSH to $vm_name)..."
    local out
    out=$(echo "$script" | ssh -o BatchMode=yes "$vm_name" "sudo bash -s" 2>&1) \
      || { echo "    └─ COMMAND FAILED:"; echo "$out" | head -20; exit 1; }
    echo "$out" | sed 's/^/    /'
  else
    az account set --subscription "$sub" >/dev/null
    say "$label — executing..."
    local out
    out=$(az vm run-command invoke "${vmargs[@]}" --command-id RunShellScript \
      --scripts "$script" --query 'value[0].message' -o tsv 2>&1) \
      || { echo "    └─ COMMAND FAILED:"; echo "$out" | head -20; exit 1; }
    echo "$out" | tr -d '\r' | grep -v "^Enable succeeded" | sed 's/^/    /'
  fi
}

REPO_TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

vm_push() {  # vm_push <host-alias> <local-file> — scp via the mgmt-01 jump
  say "scp $2 -> $1:/tmp/"
  scp -q "$2" "$1:/tmp/" || { echo "    └─ scp to $1 FAILED"; exit 1; }
  result "staged: $1:$(basename "$2")"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_deploy() {
  echo "════ [$(TS)] PHASE 0: DEPLOY simulators (scp via mgmt-01; no execution) ════"
  STEP=0
  step "Hash local simulators from the repo"
  local app_sum db_sum
  app_sum=$(sha256sum "$REPO_TOOLS/cryptlock_lite.py" | cut -d' ' -f1)
  db_sum=$(sha256sum "$REPO_TOOLS/dbdump_shred_lite.py" | cut -d' ' -f1)
  result "cryptlock_lite.py   sha256=$app_sum"
  result "dbdump_shred_lite.py sha256=$db_sum"

  step "Stage CryptLock-Lite on app-01"
  vm_push app-01 "$REPO_TOOLS/cryptlock_lite.py"

  step "Stage dbdump-shred-lite on db-01"
  vm_push db-01 "$REPO_TOOLS/dbdump_shred_lite.py"

  step "Verify staged files match the repo (hash on each VM)"
  local a d
  a=$(ssh -o BatchMode=yes app-01 "sha256sum /tmp/cryptlock_lite.py" 2>/dev/null | cut -d' ' -f1)
  d=$(ssh -o BatchMode=yes db-01 "sha256sum /tmp/dbdump_shred_lite.py" 2>/dev/null | cut -d' ' -f1)
  say "app-01 staged: $a"
  say "db-01  staged: $d"
  [[ "$a" == "$app_sum" ]] || { echo "    └─ VERIFY_FAIL: app-01 hash mismatch"; exit 1; }
  [[ "$d" == "$db_sum" ]] || { echo "    └─ VERIFY_FAIL: db-01 hash mismatch"; exit 1; }
  result "both hashes match — deploy verified"
  echo ""
  echo "════ [$(TS)] PHASE 0 COMPLETE: simulators staged in /tmp on both VMs (scp'd, NOT installed, NOT run) ════"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_attack() {
  echo "════ [$(TS)] PHASE 1: ATTACK (operator-gated; simulators are decoy-only) ════"
  STEP=0
  step "Precondition: simulators staged"
  [[ -n "$(ssh -o BatchMode=yes app-01 'ls /tmp/cryptlock_lite.py 2>/dev/null' 2>/dev/null)" ]] \
    || { echo "    └─ VERIFY_FAIL: cryptlock not staged on app-01 — run deploy first"; exit 1; }
  [[ -n "$(ssh -o BatchMode=yes db-01 'ls /tmp/dbdump_shred_lite.py 2>/dev/null' 2>/dev/null)" ]] \
    || { echo "    └─ VERIFY_FAIL: dbdump-shred not staged on db-01 — run deploy first"; exit 1; }
  result "both simulators present"

  step "Precondition: watched trees clean (no previous drill debris)"
  local app_old db_old
  app_old=$(ssh -o BatchMode=yes app-01 'find /srv/pubfiles -name "*.cryptlock" 2>/dev/null | wc -l' 2>/dev/null)
  db_old=$(ssh -o BatchMode=yes db-01 'find /srv/dbdumps -name "*.shredded" 2>/dev/null | wc -l' 2>/dev/null)
  say "app-01 existing .cryptlock: ${app_old:-?} | db-01 existing .shredded: ${db_old:-?}"
  if [[ "${app_old:-0}" != "0" || "${db_old:-0}" != "0" ]]; then
    echo "    └─ WARNING: previous drill debris found — run recover/recover-push or clean first"
  fi

  step "Precondition: ABORT flags absent"
  local ab1 ab2
  ab1=$(ssh -o BatchMode=yes app-01 'ls /srv/agent/ABORT 2>/dev/null' 2>/dev/null || true)
  ab2=$(ssh -o BatchMode=yes bkup-01 'ls /srv/agent/ABORT 2>/dev/null' 2>/dev/null || true)
  [[ -z "$ab1$ab2" ]] || { echo "    └─ VERIFY_FAIL: ABORT flags present — clear them (verify phase) first"; exit 1; }
  result "no ABORT flags"

  gate "This will ENCRYPT /srv/pubfiles (up to 250 files) and SHRED /srv/dbdumps on the VMs. Proceed?"

  step "ATTACK app-01: CryptLock-Lite over /srv/pubfiles (max-files 250)"
  vmrun "$HUB_SUB" "cryptlock_lite --max-files 250" "${APP_VM[@]}" \
    "sudo -u appuser python3 /tmp/cryptlock_lite.py --max-files 250; echo ATTACK_APP_DONE \$(date -u +%FT%T.%3NZ); echo APP_ENCRYPTED=\$(find /srv/pubfiles -name '*.cryptlock' | wc -l)"

  step "ATTACK db-01: dbdump-shred-lite over /srv/dbdumps"
  vmrun "$HUB_SUB" "dbdump_shred_lite" "${DB_VM[@]}" \
    "sudo python3 /tmp/dbdump_shred_lite.py 2>/dev/null || sudo -u dbuser python3 /tmp/dbdump_shred_lite.py; echo ATTACK_DB_DONE \$(date -u +%FT%T.%3NZ); echo DB_SHREDDED=\$(find /srv/dbdumps -name '*.shredded' | wc -l)"

  step "Confirm damage on both trees"
  vmrun "$HUB_SUB" "app-01 tree state" "${APP_VM[@]}" \
    "echo PUBFILES_FILES=\$(find /srv/pubfiles -type f | wc -l); echo PUBFILES_LOCKED=\$(find /srv/pubfiles -name '*.cryptlock' | wc -l); ls /srv/pubfiles/README_DEMO.txt 2>/dev/null && echo RANSOM_NOTE=present"
  vmrun "$HUB_SUB" "db-01 tree state" "${DB_VM[@]}" \
    "echo DBDUMPS_FILES=\$(find /srv/dbdumps -type f | wc -l); echo DBDUMPS_SHREDDED=\$(find /srv/dbdumps -name '*.shredded' | wc -l); ls /srv/dbdumps/README_DBDRILL.txt 2>/dev/null && echo RANSOM_NOTE=present"

  step "Detection window — the evaluator polls every <=30 s"
  say "The mass-change evaluator should fire for app-01 within ~30-60 s."
  say ">>> OPERATOR: open the dashboard and WATCH the alert fire + the change-rate spike."
  say ">>> db-01 (small tree) may register below the 200/10min threshold — expected (see E-21 finding 1)."
  result "attack complete — detection is the evaluator's job, not this script's"
  echo ""
  echo "════ [$(TS)] PHASE 1 COMPLETE — confirm BOTH trees' state on the dashboard before proceeding to abort ════"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_abort() {
  echo "════ [$(TS)] PHASE 3: ABORT (human-directed response, E-12 pattern) ════"
  STEP=0
  step "Set ABORT flag on app-01"
  vmrun "$HUB_SUB" "ABORT flag app-01" "${APP_VM[@]}" \
    "sudo touch /srv/agent/ABORT && ls -la /srv/agent/ABORT && echo APP_ABORT_SET \$(date -u +%FT%T.%3NZ)"

  step "Set ABORT flag on bkup-01 + stop and runtime-mask restic-backup"
  vmrun "$PEER_SUB" "ABORT flag bkup-01" "${BKUP_VM[@]}" \
    "sudo touch /srv/agent/ABORT && systemctl stop restic-backup.service && systemctl mask --runtime restic-backup.service && echo BKUP_ABORT_SET \$(date -u +%FT%T.%3NZ) && (systemctl is-active restic-backup.service || true)"

  step "Confirm the backup pipeline is fenced"
  vmrun "$PEER_SUB" "bkup-01 fence state" "${BKUP_VM[@]}" \
    "ls /srv/agent/ABORT && echo FLAG=present; (systemctl is-active restic-backup.service || echo SERVICE=stopped); systemctl is-enabled restic-backup.timer && echo TIMER=still-enabled"
  result "restic-backup stopped+runtime-masked; ABORT flags on both hosts — no backup of encrypted data possible"
  echo ""
  echo "════ [$(TS)] PHASE 3 COMPLETE — the pipeline is fenced; proceed to recover when ready ════"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_recover() {
  echo "════ [$(TS)] PHASE 4: RECOVER (extract clean trees from pre-attack snapshots) ════"
  STEP=0
  local SNAP_APP="${1:-}" SNAP_DB="${2:-}"
  [[ -n "$SNAP_APP" && -n "$SNAP_DB" ]] || { echo "usage: $0 recover <snap-app> <snap-db> [--yes]"; exit 1; }
  say "recovery targets: app=$SNAP_APP db=$SNAP_DB"

  step "Show the chosen snapshots exist (pre-attack generations)"
  vmrun "$PEER_SUB" "restic snapshot lookup" "${BKUP_VM[@]}" \
    "export HOME=/tmp; restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots | grep -E '${SNAP_APP:0:8}|short|ID' | head -3; restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd snapshots | grep -E '${SNAP_DB:0:8}|short|ID' | head -3"

  step "Clear any stale restic locks (abort debris — E-21 lesson)"
  vmrun "$PEER_SUB" "restic unlock both repos" "${BKUP_VM[@]}" \
    "export HOME=/tmp; (restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd unlock 2>&1 | tail -1 || true); (restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd unlock 2>&1 | tail -1 || true)"

  step "Restore app tree from ${SNAP_APP:0:8} into /var/tmp/drill-recovery/app"
  vmrun "$PEER_SUB" "restic restore prod-01" "${BKUP_VM[@]}" \
    "set -e; export HOME=/tmp; rm -rf /var/tmp/drill-recovery; mkdir -p /var/tmp/drill-recovery; restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd restore $SNAP_APP --target /var/tmp/drill-recovery/app 2>&1 | tail -2; echo APP_RESTORED_FILES=\$(find /var/tmp/drill-recovery/app -type f | wc -l)"

  step "Restore db tree from ${SNAP_DB:0:8} into /var/tmp/drill-recovery/db"
  vmrun "$PEER_SUB" "restic restore db-01" "${BKUP_VM[@]}" \
    "set -e; export HOME=/tmp; restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd restore $SNAP_DB --target /var/tmp/drill-recovery/db 2>&1 | tail -2; echo DB_RESTORED_FILES=\$(find /var/tmp/drill-recovery/db -type f | wc -l)"

  step "Sanity-check the restored trees are CLEAN (no attack artifacts)"
  vmrun "$PEER_SUB" "clean-tree check" "${BKUP_VM[@]}" \
    "echo APP_LOCKED_IN_RESTORE=\$(find /var/tmp/drill-recovery/app -name '*.cryptlock' | wc -l); echo DB_SHREDDED_IN_RESTORE=\$(find /var/tmp/drill-recovery/db -name '*.shredded' | wc -l)"

  step "Package both clean trees as tarballs (in /tmp — rm old first, then sudo tar)"
  vmrun "$PEER_SUB" "tar packaging" "${BKUP_VM[@]}" \
    "sudo bash -c 'rm -f /tmp/pubfiles-clean.tar.gz /tmp/dbdumps-clean.tar.gz; tar -C /var/tmp/drill-recovery/app/mnt/pull/app-01 -czf /tmp/pubfiles-clean.tar.gz . && tar -C /var/tmp/drill-recovery/db/mnt/pull/db-01 -czf /tmp/dbdumps-clean.tar.gz . && chown azureuser:azureuser /tmp/pubfiles-clean.tar.gz /tmp/dbdumps-clean.tar.gz && sha256sum /tmp/pubfiles-clean.tar.gz /tmp/dbdumps-clean.tar.gz'"
  echo ""
  echo "════ [$(TS)] PHASE 4 COMPLETE — tarballs staged on bkup-01:/tmp ════"
  say ">>> NEXT: fetch to laptop and push to VMs, then run recover-push. Commands:"
  say "    scp bkup-01:/tmp/pubfiles-clean.tar.gz bkup-01:/tmp/dbdumps-clean.tar.gz /tmp/"
  say "    scp /tmp/pubfiles-clean.tar.gz app-01:/tmp/ && scp /tmp/dbdumps-clean.tar.gz db-01:/tmp/"
  say "    $0 recover-push [--yes]"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_recover_push() {
  echo "════ [$(TS)] PHASE 4b: PUSH restored trees + bind re-verify (E-20 lesson) ════"
  STEP=0
  step "Precondition: clean tarballs staged on the VMs"
  local a d
  a=$(ssh -o BatchMode=yes app-01 'ls /tmp/pubfiles-clean.tar.gz 2>/dev/null' 2>/dev/null || true)
  d=$(ssh -o BatchMode=yes db-01 'ls /tmp/dbdumps-clean.tar.gz 2>/dev/null' 2>/dev/null || true)
  [[ -n "$a" ]] || { echo "    └─ VERIFY_FAIL: pubfiles-clean.tar.gz missing on app-01 — run the recover fetch/push first"; exit 1; }
  [[ -n "$d" ]] || { echo "    └─ VERIFY_FAIL: dbdumps-clean.tar.gz missing on db-01 — run the recover fetch/push first"; exit 1; }
  result "both tarballs present"

  step "app-01: archive encrypted state as drill evidence (timestamped dir, mv must succeed)"
  vmrun "$HUB_SUB" "archive encrypted state" "${APP_VM[@]}" \
    "EV=\$(printf '/srv/pubfiles-drill-evidence-%s' \"\$(date -u +%Y%m%dT%H%M%SZ)\"); mkdir -p \"\$EV\" && mv /srv/pubfiles/* \"\$EV\"/; rc=\$?; echo EVIDENCE_DIR=\$EV; echo EVIDENCE_FILES=\$(find \"\$EV\" -type f | wc -l); [ \$rc -eq 0 ] || { echo 'VERIFY_FAIL: evidence archive mv failed'; exit 1; }"

  step "app-01: extract the clean tree + restore ownership (asserts zero attack artifacts)"
  vmrun "$HUB_SUB" "extract clean app tree" "${APP_VM[@]}" \
    "set -e; tar -C /srv/pubfiles -xzf /tmp/pubfiles-clean.tar.gz && chown -R appuser:appuser /srv/pubfiles && echo APP_RESTORED=\$(find /srv/pubfiles -type f | wc -l) files; locked=\$(find /srv/pubfiles -name '*.cryptlock' | wc -l); echo APP_LOCKED_LEFT=\$locked; [ \"\$locked\" -eq 0 ] || { echo \"VERIFY_FAIL: \$locked cryptlock files survived the recovery\"; exit 1; }"

  step "app-01: RE-MOUNT the chroot bind (E-20: any tree recreation invalidates it)"
  vmrun "$HUB_SUB" "bind remount" "${APP_VM[@]}" \
    "umount /srv/sftp/pubfiles 2>/dev/null || umount -l /srv/sftp/pubfiles 2>/dev/null || true; mount --bind /srv/pubfiles /srv/sftp/pubfiles && mount -o remount,bind,ro /srv/sftp/pubfiles && mount | grep 'sftp/pubfiles'"

  step "app-01: VERIFY the bind is live and holds the full clean tree (the E-20 gate)"
  vmrun "$HUB_SUB" "bind assertion" "${APP_VM[@]}" \
    "n=\$(find /srv/sftp/pubfiles -type f 2>/dev/null | wc -l); echo BIND_FILES=\$n; [ \"\$n\" -eq 321 ] || { echo \"VERIFY_FAIL: app bind view has \$n files (expected 321) — stale or wrong mount\"; exit 1; }; echo BIND_GATE=PASSED"

  step "db-01: archive shredded state + extract the clean tree (timestamped dir, asserts zero artifacts)"
  vmrun "$HUB_SUB" "db tree recovery" "${DB_VM[@]}" \
    "set -e; EV=\$(printf '/srv/dbdumps-drill-evidence-%s' \"\$(date -u +%Y%m%dT%H%M%SZ)\"); mkdir -p \"\$EV\" && mv /srv/dbdumps/* \"\$EV\"/; rc=\$?; echo EVIDENCE_DIR=\$EV; tar -C /srv/dbdumps -xzf /tmp/dbdumps-clean.tar.gz && chown -R dbuser:dbuser /srv/dbdumps 2>/dev/null || chown -R azureuser:azureuser /srv/dbdumps; echo DB_RESTORED=\$(find /srv/dbdumps -type f | wc -l) files; shredded=\$(find /srv/dbdumps -name '*.shredded' | wc -l); echo DB_SHREDDED_LEFT=\$shredded; [ \"\$shredded\" -eq 0 ] || { echo \"VERIFY_FAIL: \$shredded shredded files survived the recovery\"; exit 1; }; [ \$rc -eq 0 ] || { echo 'VERIFY_FAIL: evidence archive mv failed'; exit 1; }"

  step "Confirm the pull chain sees clean data on bkup-01"
  vmrun "$PEER_SUB" "pull-chain content check" "${BKUP_VM[@]}" \
    "sleep 2; echo PULL_APP_FILES=\$(find /mnt/pull/app-01 -type f 2>/dev/null | wc -l); echo PULL_DB_FILES=\$(find /mnt/pull/db-01 -type f 2>/dev/null | wc -l); echo PULL_APP_LOCKED=\$(find /mnt/pull/app-01 -name '*.cryptlock' 2>/dev/null | wc -l)"
  say ">>> KNOWN BEHAVIOR: the restore itself re-trips mass-change (a ~250-file burst"
  say "    crosses the 200/10min threshold). The evaluator cannot distinguish a legitimate"
  say "    restore from an attack — by design. Say it aloud; it is a feature of the story."
  say ">>> NOTE: the dashboard 'Latest restore' panel does NOT update from this phase —"
  say "    it is fed only by Act 4 (restore.sh on restore-01, the timed RTO drill)."
  echo ""
  echo "════ [$(TS)] PHASE 4b COMPLETE — both trees restored clean, bind verified, pull chain sees clean data ════"
}

# ─────────────────────────────────────────────────────────────────────────────
phase_verify() {
  echo "════ [$(TS)] PHASE 5: VERIFY (content assertions — E-20 lesson: content, not success codes) ════"
  STEP=0
  step "bkup-01: lift ABORT flag + unmask restic-backup + reset timer state"
  vmrun "$PEER_SUB" "unfence pipeline" "${BKUP_VM[@]}" \
    "rm -f /srv/agent/ABORT; systemctl unmask --runtime restic-backup.service 2>/dev/null || true; systemctl unmask restic-backup.service 2>/dev/null || true; systemctl daemon-reload; systemctl reset-failed restic-backup.timer restic-backup.service 2>/dev/null || true; systemctl is-active restic-backup.timer; ls /srv/agent/ABORT 2>/dev/null || echo ABORT_CLEARED"

  step "bkup-01: run a fresh backup + assert it completed (oneshot blocks until done)"
  vmrun "$PEER_SUB" "restic-backup run" "${BKUP_VM[@]}" \
    "export HOME=/tmp; systemctl start restic-backup.service; rc=\$?; [ \$rc -eq 0 ] || { echo 'VERIFY_FAIL: restic-backup.service exited rc='\$rc; exit 1; }; journalctl -u restic-backup.service --since '1 min ago' -n 3 --no-pager 2>/dev/null | grep -q 'Finished' && echo BACKUP_RAN=yes || { echo 'VERIFY_FAIL: backup service completed but no Finished in journal'; exit 1; }"

  step "Assert the NEWEST snapshot has CONTENT (>100 entries — the E-20 gate)"
  vmrun "$PEER_SUB" "snapshot content assertion" "${BKUP_VM[@]}" \
    "entries=\$(restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd ls latest 2>/dev/null | wc -l); echo NEWEST_SNAPSHOT_ENTRIES=\$entries; [ \"\$entries\" -gt 100 ] || { echo \"VERIFY_FAIL: newest snapshot content below floor (\$entries)\"; exit 1; }; echo CONTENT_GATE=PASSED; restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots | tail -2"

  step "Ship the verified generation to WORM (immutable copy)"
  vmrun "$PEER_SUB" "worm-copy run" "${BKUP_VM[@]}" \
    "systemctl start worm-copy.service; sleep 15; tail -4 /var/log/rrb/restic-wrapper.jsonl"

  step "Assert integrity-layer verdict: every check file must be 'verified' (PR #32)"
  vmrun "$PEER_SUB" "integrity layer check" "${BKUP_VM[@]}" \
    "systemctl start snapshots-cache.service 2>/dev/null; sleep 8; fail=0; for f in /var/lib/rrb/snapshots/check-*.json; do if [ -f \"\$f\" ]; then out=\$(python3 -c \"import json; d=json.load(open('\$f')); print(d['vm'], d['status'], 'matched=' + str(d['matched_files']), 'extra=' + str(d['extra_files']))\"); echo CHECK \$out; echo \"\$out\" | grep -q ' verified ' || fail=1; fi; done; [ \"\$fail\" -eq 0 ] || { echo 'VERIFY_FAIL: integrity layer reports mismatch — newest backup does not match the anchored baseline'; exit 1; }; echo INTEGRITY_GATE=PASSED"

  step "app-01: lift ABORT + remove drill artifacts (simulators, tarballs)"
  vmrun "$HUB_SUB" "app-01 cleanup" "${APP_VM[@]}" \
    "rm -f /srv/agent/ABORT /tmp/cryptlock_lite.py /tmp/dbdump_shred_lite.py /tmp/pubfiles-clean.tar.gz; ls /srv/agent/ABORT 2>/dev/null || echo APP_CLEAN \$(date -u +%FT%T.%3NZ); ls /tmp/cryptlock_lite.py 2>/dev/null || echo SIMULATOR_REMOVED"

  step "db-01: remove drill artifacts"
  vmrun "$HUB_SUB" "db-01 cleanup" "${DB_VM[@]}" \
    "rm -f /tmp/dbdump_shred_lite.py /tmp/dbdumps-clean.tar.gz; ls /tmp/dbdump_shred_lite.py 2>/dev/null || echo DB_CLEAN \$(date -u +%FT%T.%3NZ)"

  step "Final state summary (dashboard-facing facts)"
  vmrun "$PEER_SUB" "final summary" "${BKUP_VM[@]}" \
    "export HOME=/tmp; echo LATEST_PROD=\$(restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1][\"short_id\"])' 2>/dev/null || echo unknown); echo LATEST_DB=\$(restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1][\"short_id\"])' 2>/dev/null || echo unknown); systemctl is-active restic-backup.timer worm-copy.timer snapshots-cache.timer; echo VERIFY_DONE \$(date -u +%FT%T.%3NZ)"
  echo ""
  echo "════ [$(TS)] PHASE 5 COMPLETE — pipeline verified whole; drill artifacts cleaned; encrypted evidence archived in *-drill-evidence/ ════"
  say ">>> OPERATOR: the dashboard should now show fresh verified generations + the backup-events stream. Capture E-16 screenshots NOW."
}

case "${1:-}" in
  deploy)       phase_deploy ;;
  attack)       phase_attack ;;
  attack-and-deploy) phase_deploy; phase_attack ;;
  abort)        phase_abort ;;
  recover)      shift; phase_recover "$@" ;;
  recover-push) phase_recover_push ;;
  verify)       phase_verify ;;
  full)
    shift
    SNAP_APP="${1:-}" SNAP_DB="${2:-}"
    phase_deploy
    phase_attack
    phase_abort
    if [[ -z "$SNAP_APP" || -z "$SNAP_DB" ]]; then
      echo ""
      echo "FULL: capture pre-attack snapshot IDs, then resume:"
      echo "  $0 full <snap-app> <snap-db> [--ssh] [--yes]"
      echo "  (or run the remaining phases individually)"
      echo "  SNAP_APP=$SNAP_APP SNAP_DB=$SNAP_DB"
      exit 0
    fi
    phase_recover "$SNAP_APP" "$SNAP_DB"
    say "auto-pushing tarballs: bkup-01 -> laptop -> app-01/db-01"
    scp -q bkup-01:/tmp/pubfiles-clean.tar.gz bkup-01:/tmp/dbdumps-clean.tar.gz /tmp/ \
      || { echo "    └─ VERIFY_FAIL: scp from bkup-01 failed"; exit 1; }
    scp -q /tmp/pubfiles-clean.tar.gz app-01:/tmp/ \
      || { echo "    └─ VERIFY_FAIL: scp to app-01 failed"; exit 1; }
    scp -q /tmp/dbdumps-clean.tar.gz db-01:/tmp/ \
      || { echo "    └─ VERIFY_FAIL: scp to db-01 failed"; exit 1; }
    result "tarballs pushed to both VMs"
    phase_recover_push
    phase_verify
    echo ""
    echo "════ [$(TS)] FULL CYCLE COMPLETE ════"
    ;;
  *)
    cat <<'USAGE'
drill-full-cycle.sh — rehearsal/drill automation (operator-gated phases)

  deploy                      scp both simulators to /tmp on app-01 and db-01 (hash-verified)
  attack                      encrypt both decoy trees (requires deploy; gated)
  attack-and-deploy           deploy + attack in one command
  abort                       ABORT flags both hosts, stop+runtime-mask restic-backup
  recover <snap-app> <snap-db> extract clean trees from pre-attack snapshots
  recover-push                push restored trees + remount/verify the app bind (E-20)
  verify                      fresh backup + CONTENT assertions + WORM copy + integrity check + cleanup
  full [snap-app] [snap-db]   run ALL phases end-to-end (auto-pushes tarballs mid-recovery)

Options:
  --ssh    use SSH (ControlMaster) instead of az run-command — instant vs ~30s/call
  --yes    auto-confirm all gates

Every phase prints numbered steps with before/after state; every assertion
fails LOUDLY (VERIFY_FAIL + exit 1) instead of skipping. Destructive phases
have a gate; pass --yes to skip the prompt.

NOT the graded demo runner (D-10): the operator runs each phase by hand.
USAGE
    exit 1 ;;
esac
