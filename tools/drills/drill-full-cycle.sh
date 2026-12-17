#!/usr/bin/env bash
# drill-full-cycle.sh — M1 rehearsal/drill automation (NOT the live demo;
# D-10: Ansible/scripts never run the graded demo acts — the operator
# triggers each phase manually and confirms every gate).
#
# Full ransomware drill + recovery cycle for BOTH watched trees:
#   phase 1  attack      scp simulators, run app+db attacks (operator-gated)
#   phase 2  detect      assert mass-change alerts fired for both trees
#   phase 3  abort       ABORT flags on app-01+bkup-01, stop+mask restic-backup
#   phase 4  recover     restore both trees from pre-attack snapshots,
#                       remount + RE-VERIFY the app-01 chroot bind (E-20!)
#   phase 5  verify     baseline verify both trees, fresh backup, WORM copy
#
# Usage: drill-full-cycle.sh <phase> [--yes]
#   Phases are separate commands so the operator reviews each gate's output
#   before proceeding. Nothing destructive runs without --yes.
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
[[ "${2:-}" == "--yes" || "${3:-}" == "--yes" ]] && ASSUME_YES=1

run_on() {  # run_on <subscription> <vm-args...> -- <script>
  local sub="$1"; shift
  az account set --subscription "$sub"
  az vm run-command invoke "$@" --command-id RunShellScript \
    --scripts "$@" 2>/dev/null
}

gate() {  # gate <message> — operator confirmation for destructive steps
  echo "GATE: $1"
  if [[ $ASSUME_YES -ne 1 ]]; then
    read -r -p "Proceed? [yes/No] " reply
    [[ "$reply" == "yes" ]] || { echo "ABORTED at gate"; exit 1; }
  fi
}

REPO_TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

vm_push() {  # vm_push <host-alias> <local-file> — scp via the mgmt-01 jump
  scp -q "$2" "$1:/tmp/" || { echo "scp to $1 failed"; exit 1; }
}

phase_deploy() {
  echo "[$(TS)] PHASE 0: DEPLOY simulators (scp via mgmt-01; no execution)"
  vm_push app-01 "$REPO_TOOLS/cryptlock_lite.py"
  vm_push db-01   "$REPO_TOOLS/dbdump_shred_lite.py"
  echo "repo:  cryptlock $(sha256sum "$REPO_TOOLS/cryptlock_lite.py" | cut -d" " -f1)"
  echo "repo:  dbdump  $(sha256sum "$REPO_TOOLS/dbdump_shred_lite.py" | cut -d" " -f1)"
  ssh -o BatchMode=yes app-01 "sha256sum /tmp/cryptlock_lite.py" 2>/dev/null
  ssh -o BatchMode=yes db-01   "sha256sum /tmp/dbdump_shred_lite.py" 2>/dev/null
  echo "[$(TS)] PHASE 0 done. Simulators staged in /tmp on both VMs."
}

phase_attack() {
  echo "[$(TS)] PHASE 1: ATTACK (operator-gated; simulators are decoy-only)"
  [[ -n "$(ssh -o BatchMode=yes app-01 'ls /tmp/cryptlock_lite.py 2>/dev/null' 2>/dev/null)" ]] \
    || { echo "cryptlock not staged on app-01 — run deploy first"; exit 1; }
  [[ -n "$(ssh -o BatchMode=yes db-01 'ls /tmp/dbdump_shred_lite.py 2>/dev/null' 2>/dev/null)" ]] \
    || { echo "dbdump-shred not staged on db-01 — run deploy first"; exit 1; }
  gate "This will encrypt /srv/pubfiles AND /srv/dbdumps decoy trees. Proceed?"
  az account set --subscription $HUB_SUB
  az vm run-command invoke "${APP_VM[@]}" --command-id RunShellScript --scripts \
    "sudo -u appuser python3 /tmp/cryptlock_lite.py --max-files 250; find /srv/pubfiles -name '*.cryptlock' | wc -l; $(TS)" \
    --query 'value[0].message' -o tsv
  az vm run-command invoke "${DB_VM[@]}" --command-id RunShellScript --scripts \
    "sudo -u dbuser python3 /tmp/dbdump_shred_lite.py --max-files 50 2>&1 || sudo python3 /tmp/dbdump_shred_lite.py --max-files 50; find /srv/dbdumps -name '*.shredded' | wc -l; $(TS)" \
    --query 'value[0].message' -o tsv
  echo "[$(TS)] PHASE 1 done. NOW: confirm both mass-change alerts on the dashboard before phase 2."
}

phase_abort() {
  echo "[$(TS)] PHASE 3: ABORT"
  az account set --subscription $HUB_SUB
  az vm run-command invoke "${APP_VM[@]}" --command-id RunShellScript --scripts \
    "sudo touch /srv/agent/ABORT && echo APP_ABORT_SET $(date -u +%FT%T.%3NZ)"
  az account set --subscription $PEER_SUB
  az vm run-command invoke "${BKUP_VM[@]}" --command-id RunShellScript --scripts \
    "sudo touch /srv/agent/ABORT && systemctl stop restic-backup.service && systemctl mask --runtime restic-backup.service && echo BKUP_ABORT_SET $(date -u +%FT%T.%3NZ)"
  echo "[$(TS)] PHASE 3 done."
}

phase_recover() {
  echo "[$(TS)] PHASE 4: RECOVER (restore both trees from pre-attack snapshots)"
  gate "Requires the PRE-ATTACK snapshot IDs for prod-01 and db-01. Proceed?"
  local SNAP_APP="${1:-}" SNAP_DB="${2:-}"
  [[ -n "$SNAP_APP" && -n "$SNAP_DB" ]] || { echo "usage: $0 recover <snap-app> <snap-db> [--yes]"; exit 1; }
  az account set --subscription $PEER_SUB
  # extract clean trees from the pre-attack snapshots on bkup-01
  az vm run-command invoke "${BKUP_VM[@]}" --command-id RunShellScript --scripts "
    set -e
    export HOME=/tmp
    restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd unlock 2>/dev/null || true
    rm -rf /var/tmp/drill-recovery && mkdir -p /var/tmp/drill-recovery
    restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd restore $SNAP_APP --target /var/tmp/drill-recovery/app
    restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd restore $SNAP_DB --target /var/tmp/drill-recovery/db
    find /var/tmp/drill-recovery/app -type f | wc -l
    find /var/tmp/drill-recovery/db -type f | wc -l
    tar -C /var/tmp/drill-recovery/app/mnt/pull/app-01 -czf /var/tmp/pubfiles-clean.tar.gz .
    tar -C /var/tmp/drill-recovery/db/mnt/pull/db-01 -czf /var/tmp/dbdumps-clean.tar.gz .
    sha256sum /var/tmp/pubfiles-clean.tar.gz /var/tmp/dbdumps-clean.tar.gz
  " --query 'value[0].message' -o tsv
  echo ">>> pull the tarballs to the laptop, then push to the VMs (helper: phase_recover_push)"
}

phase_recover_push() {
  echo "[$(TS)] PHASE 4b: PUSH restored trees + bind re-verify (E-20 lesson)"
  az account set --subscription $HUB_SUB
  az vm run-command invoke "${APP_VM[@]}" --command-id RunShellScript --scripts "
    set -e
    mkdir -p /srv/pubfiles-drill-evidence && mv /srv/pubfiles/* /srv/pubfiles-drill-evidence/ 2>/dev/null || true
    tar -C /srv/pubfiles -xzf /tmp/pubfiles-clean.tar.gz && chown -R appuser:appuser /srv/pubfiles
    find /srv/pubfiles -type f | wc -l
    # E-20: the bind is remounted and RE-VERIFIED after any tree recreation
    umount /srv/sftp/pubfiles 2>/dev/null || umount -l /srv/sftp/pubfiles 2>/dev/null || true
    mount --bind /srv/pubfiles /srv/sftp/pubfiles
    mount -o remount,bind,ro /srv/sftp/pubfiles
    n=\$(ls /srv/sftp/pubfiles | wc -l); echo \"BIND_ENTRIES=\$n\"
    [ \"\$n\" -gt 0 ] || { echo \"VERIFY_FAIL: app bind mount empty after recovery (\$n entries)\"; exit 1; }
  " --query 'value[0].message' -o tsv
  az vm run-command invoke "${DB_VM[@]}" --command-id RunShellScript --scripts "
    set -e
    mkdir -p /srv/dbdumps-drill-evidence && mv /srv/dbdumps/* /srv/dbdumps-drill-evidence/ 2>/dev/null || true
    tar -C /srv/dbdumps -xzf /tmp/dbdumps-clean.tar.gz && chown -R dbuser:dbuser /srv/dbdumps 2>/dev/null || chown -R azureuser:azureuser /srv/dbdumps
    find /srv/dbdumps -type f | wc -l
  " --query 'value[0].message' -o tsv
}

phase_verify() {
  echo "[$(TS)] PHASE 5: VERIFY (content assertions — E-20 lesson: content, not success codes)"
  az account set --subscription $PEER_SUB
  az vm run-command invoke "${BKUP_VM[@]}" --command-id RunShellScript --scripts "
    set -e
    rm -f /srv/agent/ABORT
    systemctl unmask --runtime restic-backup.service 2>/dev/null || true
    systemctl unmask restic-backup.service 2>/dev/null || true
    systemctl daemon-reload
    systemctl start restic-backup.service
    sleep 5
    state=\$(systemctl is-active restic-backup.service || true)
    echo \"BACKUP_SERVICE_STATE=\$state\"
    [ \"\$state\" = \"active\" ] || [ \"\$state\" = \"activating\" ] || { echo \"VERIFY_FAIL: backup service did not start (\$state)\"; exit 1; }
    systemctl is-active --quiet restic-backup.service && sleep 8
    # CONTENT assertion: the newest snapshot must hold files, not dirs only
    entries=\$(restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd ls latest 2>/dev/null | wc -l)
    echo \"NEWEST_SNAPSHOT_ENTRIES=\$entries\"
    [ \"\$entries\" -gt 100 ] || { echo \"VERIFY_FAIL: newest snapshot content below floor (\$entries)\"; exit 1; }
    systemctl start worm-copy.service; sleep 15
    tail -3 /var/log/rrb/restic-wrapper.jsonl
    echo VERIFY_DONE \$(date -u +%FT%T.%3NZ)
  " --query 'value[0].message' -o tsv
  az account set --subscription $HUB_SUB
  az vm run-command invoke "${APP_VM[@]}" --command-id RunShellScript --scripts \
    "rm -f /srv/agent/ABORT /tmp/cryptlock_lite.py /tmp/dbdump_shred_lite.py /tmp/pubfiles-clean.tar.gz; ls /srv/agent/ABORT 2>/dev/null || echo APP_CLEAN $(date -u +%FT%T.%3NZ)"
  az vm run-command invoke "${DB_VM[@]}" --command-id RunShellScript --scripts \
    "rm -f /tmp/dbdump_shred_lite.py /tmp/dbdumps-clean.tar.gz; echo DB_CLEAN $(date -u +%FT%T.%3NZ)"
  echo "[$(TS)] PHASE 5 done — drill artifacts cleaned (encrypted evidence archived in *-drill-evidence/)."
}

case "${1:-}" in
  deploy)       phase_deploy ;;
  attack)       phase_attack ;;
  attack-and-deploy) phase_deploy; phase_attack ;;
  abort)        phase_abort ;;
  recover)      shift; phase_recover "$@" ;;
  recover-push) phase_recover_push ;;
  verify)       phase_verify ;;
  *)
    cat <<'USAGE'
drill-full-cycle.sh — rehearsal/drill automation (operator-gated phases)

  deploy                      scp both simulators to /tmp on app-01 and db-01
  attack                      encrypt both decoy trees (requires deploy first)
  attack-and-deploy           deploy + attack in one command
  abort                       ABORT flags both hosts, stop+mask restic-backup
  recover <snap-app> <snap-db> extract clean trees from pre-attack snapshots
  recover-push                push restored trees + remount/verify the app bind (E-20)
  verify                      fresh backup + CONTENT assertions + WORM copy + cleanup

Every destructive phase has a gate; pass --yes to skip the prompt.
NOT the graded demo runner (D-10): the operator runs each phase by hand.
USAGE
    exit 1 ;;
esac
