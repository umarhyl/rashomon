#!/usr/bin/env bash
# demo-acts.sh — M1 demo-day act runner (Acts 0, 2, 3, 4).
#
# Companion to drill-full-cycle.sh (which covers Act 1 + recovery).
# D-10 compliant: the operator runs each act BY HAND, one command per act,
# with gates and narration cues. This is a memory prosthesis, not an
# auto-demo: every destructive or graded moment still needs a human keypress.
#
#   act0   green board: policy_sync, timers, snapshots, dashboard ping
#   act2   WORM delete attempt from mgmt-01 (EXPECT 409 — the point is the
#          denial), then watch the deny row + alert land
#   act3   part 1: prod->bkup SSH attempt (EXPECT fw drop timeout)
#          part 2: copy-SAS abuse attempts (EXPECT 403s; needs the SAS —
#          otherwise prints the honest fixture-narration fallback)
#   act4   the timed restore drill on restore-01 (M4's restore.sh with the
#          runbook env assembled; needs the read-only SAS file)
#
# Usage: demo-acts.sh <act> [params] [--yes]
set -euo pipefail

HUB_SUB=e47e2951-e971-4c5e-b4f9-a462b1ec79cf
PEER_SUB=39677d40-b6b8-4615-8a3e-bed00af30cfc
APP_VM=(-g rrg -n app-01)
DB_VM=(-g rrg -n db-01)
BKUP_VM=(-g rrg-peer -n bkup-01)
MGMT_VM=(-g rrg-peer -n mgmt-01)
RESTORE_VM=(-g rrg-peer -n restore-01)
TS() { date -u +%FT%T.%3NZ; }
ASSUME_YES=0
for a in "$@"; do [[ "$a" == "--yes" ]] && ASSUME_YES=1; done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

STEP=0
step() { STEP=$((STEP+1)); echo ""; echo "── [$STEP] $* [$(TS)]"; }
say() { echo "    $*"; }
narrate() { echo "    🗣  SAY: $*"; }
result() { echo "    └─ $*"; }

gate() {
  echo ""
  echo "GATE: $1"
  if [[ $ASSUME_YES -ne 1 ]]; then
    read -r -p "Proceed? [yes/No] " reply
    [[ "$reply" == "yes" ]] || { echo "ABORTED at gate"; exit 1; }
  else
    say "(--yes given: auto-confirmed)"
  fi
}

vmrun() {  # vmrun <subscription> <label> <vm-args...> -- <script>
  local sub="$1" label="$2"; shift 2
  az account set --subscription "$sub" >/dev/null
  say "$label — executing..."
  local out
  out=$(az vm run-command invoke "$@" --command-id RunShellScript \
    --scripts "$@" 2>&1) || { echo "    └─ COMMAND FAILED:"; echo "$out" | grep -v "Enable succeeded" | head -20; exit 1; }
  echo "$out" | tr -d '\r' | grep -v "Enable succeeded" | sed 's/^/    /'
}

# ═══════════════════════════ ACT 0: GREEN BOARD ═══════════════════════════
phase_act0() {
  echo "════ [$(TS)] ACT 0: BASELINE / GREEN BOARD (2.5 min) ════"
  STEP=0
  step "Frozen policy = 0 drift (run locally)"
  (cd "$REPO_ROOT" && python3 tools/policy_sync.py --check) | tail -1 | sed 's/^/    /'
  narrate "\"Every control maps to frozen policies P-1..P-7; alert text is verbatim. Zero drift.\""

  step "bkup-01: all timers active + snapshot generations"
  vmrun "$PEER_SUB" "timers + snapshots" "${BKUP_VM[@]}" \
    "systemctl is-active restic-backup.timer worm-copy.timer snapshots-cache.timer; export HOME=/tmp; echo PROD_GENERATIONS=\$(restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots | wc -l); echo DB_GENERATIONS=\$(restic -r /srv/restic/db-01 --password-file /etc/restic/db-01.pwd snapshots | wc -l)"
  narrate "\"Two-plus clean generations, hourly cadence, WORM copies shipping.\""

  step "bkup-01: integrity layer status (the E-20 control)"
  vmrun "$PEER_SUB" "integrity check files" "${BKUP_VM[@]}" \
    "for f in /var/lib/rrb/snapshots/check-*.json; do [ -f \"\$f\" ] && python3 -c \"import json; d=json.load(open('\$f')); print('CHECK', d['vm'], d['status'], 'matched=' + str(d['matched_files']))\"; done"

  step "mgmt-01: dashboard + evaluator alive"
  vmrun "$PEER_SUB" "dashboard ping" "${MGMT_VM[@]}" \
    "systemctl is-active evaluator.service dashboard.service puller.timer; curl -sk -o /dev/null -w 'DASHBOARD_HTTP=%{http_code}\n' https://127.0.0.1:8443/api/state"
  result "green board complete — state the RPO (24h) and WORM lock (until 2027-01-15) aloud"
}

# ═══════════════════════════ ACT 2: WORM DELETE ATTEMPT ═══════════════════
phase_act2() {
  echo "════ [$(TS)] ACT 2 — S2: ATTACKERS TRY TO DELETE THE BACKUPS (2.5 min) ════"
  STEP=0
  narrate "\"Even with full backup credentials, the locked WORM copy cannot be deleted — and the attempt itself is visible.\""
  step "Show the locked WORM container state (control plane)"
  az account set --subscription $HUB_SUB >/dev/null
  az rest --method GET --url "https://management.azure.com/subscriptions/$HUB_SUB/resourceGroups/rrg/providers/Microsoft.Storage/storageAccounts/strrbhub/blobServices/default/containers/worm-backups/immutabilityPolicies/default?api-version=2023-05-01" --query 'properties.state' -o tsv | sed 's/^/    IMMUTABILITY_STATE=/'
  narrate "\"Container-level 30-day lock, set once via ARM, witnessed (E-06). Locked means nobody — not even us — flips it back before 2027-01-15.\""

  step "THE ATTACK: attempt a blob delete from mgmt-01 with the backup identity (EXPECT HTTP 409)"
  gate "This attempts a DELETE on an already-immutable probe blob — the WORM layer must refuse it. Proceed?"
  vmrun "$PEER_SUB" "MSI-authenticated DELETE attempt" "${MGMT_VM[@]}" \
    "bash -c 'TOK=\$(curl -s -H Metadata:true \"http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https://storage.azure.com/\" | python3 -c \"import json,sys;print(json.load(sys.stdin)[\\\"access_token\\\"])\"); curl -s -X DELETE -o /dev/null -w \"DELETE_HTTP=%{http_code}\n\" -H \"Authorization: Bearer \$TOK\" -H \"x-ms-version: 2021-08-06\" \"https://strrbhub.blob.core.windows.net/worm-backups/e07-probe/probe-20261216T160017Z.txt\"; curl -s -X DELETE -H \"Authorization: Bearer \$TOK\" -H \"x-ms-version: 2021-08-06\" \"https://strrbhub.blob.core.windows.net/worm-backups/e07-probe/probe-20261216T160017Z.txt\" | grep -oE \"<Code>[^<]*|<Message>[^<]*\" | head -2'"
  narrate "\"HTTP 409, BlobImmutableDueToPolicy — the storage layer itself refuses. The bytes are untouchable regardless of credentials.\""

  step "Watch the attempt land in the deny feed + alert (poller cadence, may take a cycle)"
  gate "Wait up to 6 min for the Log Analytics poller to pick up the denial (or show the last one)?"
  vmrun "$PEER_SUB" "deny feed + alert check" "${MGMT_VM[@]}" \
    "echo LAST_DENY_ROWS:; sudo tail -2 /var/lib/rrb-m3/azure.jsonl 2>/dev/null | head -2; echo LAST_ALERT:; sudo tail -1 /var/lib/rrb-m3/alerts.jsonl | python3 -c 'import json,sys; r=json.loads(sys.stdin.read()); print(r[\"type\"], r[\"detected_at\"], \"files:\", r[\"file_count\"])' 2>/dev/null || true"
  result "\"The attack is both futile AND visible\" — key line, say it before moving on"
}

# ═══════════════════════════ ACT 3: NETWORK + SAS ABUSE ═══════════════════
phase_act3() {
  echo "════ [$(TS)] ACT 3 — S4: BACKUP ACCOUNT & NETWORK ABUSE (3.0 min) ════"
  STEP=0
  narrate "\"Credential asymmetry: compromised prod cannot reach the backup zone, and the copy SAS can create but never read, list, or delete.\""

  step "PART 1 — THE ATTACK: from app-01, SSH toward bkup-01 (EXPECT timeout — fw-01 drops it)"
  vmrun "$HUB_SUB" "prod->bkup SSH attempt" "${APP_VM[@]}" \
    "echo ATTEMPT: ssh azureuser@10.12.30.5 from app-01; timeout 12 ssh -o ConnectTimeout=8 -o BatchMode=yes azureuser@10.12.30.5 true; echo SSH_RC=\$? (124=timeout/dropped)"
  narrate "\"Pull-only means bkup-01 initiates connections to prod on port 22. Prod-initiated NEW toward the backup zone hits an explicit, LOGGED drop at fw-01.\""

  step "Show the drop logged (fw-01 journald + deny feed)"
  vmrun "$PEER_SUB" "deny feed check" "${MGMT_VM[@]}" \
    "echo LAST_FW_DENY:; sudo tail -1 /var/lib/rrb-m3/fw.jsonl 2>/dev/null; echo LAST_FW_ALERT:; sudo grep fw-drop /var/lib/rrb-m3/alerts.jsonl 2>/dev/null | tail -1 | python3 -c 'import json,sys; r=json.loads(sys.stdin.read()); print(r[\"detected_at\"], \"trigger:\", r[\"trigger\"][:60])' 2>/dev/null || echo '(no fw-drop alert row yet — poller cadence)'"

  step "PART 2 — SAS scope abuse: attempt LIST/READ/DELETE with the create-only SAS (EXPECT 403s)"
  if [[ -n "${RRB_DEMO_SAS:-}" ]]; then
    gate "Run the three SAS abuse attempts from mgmt-01 (each must 403). Proceed?"
    vmrun "$PEER_SUB" "SAS abuse attempts" "${MGMT_VM[@]}" \
      "bash -c 'SAS_FILE=/tmp/demo-sas; for OP in LIST GET DELETE; do case \$OP in LIST) URL=\"https://strrbhub.blob.core.windows.net/worm-backups?restype=container&comp=list&\${SAS}\";; GET) URL=\"https://strrbhub.blob.core.windows.net/worm-backups/e07-probe/probe-20261216T160017Z.txt?\${SAS}\";; DELETE) URL=\"https://strrbhub.blob.core.windows.net/worm-backups/e07-probe/probe-20261216T160017Z.txt?\${SAS}\";; esac; echo \"\$OP -> HTTP \$(curl -s -o /dev/null -w \"%{http_code}\" -X \$OP \"\$URL\")\"; done'"
    narrate "\"403 AuthorizationPermissionMismatch on every non-create verb: the SAS is create-only by construction (E-04/E-05).\""
  else
    say "RRB_DEMO_SAS not set — falling back to the honest narration path:"
    say "  (1) M2 mints/shows the sp=c SAS, runs tools/sas_check.sh dry-run"
    say "  (2) the credential-abuse alert is shown from the GOLDEN FIXTURE"
    say "      (tests/fixtures/alerts/credential-abuse.json — no live emitter yet,"
    say "      M3 backlog issue #4) — STATE THAT STATUS ALOUD, it's in the script."
    result "fixture narration mode (honest fallback per demo script)"
  fi

  step "Show the DENIED panel on the dashboard"
  say ">>> OPERATOR: switch the projected screen to the dashboard DENIED panel —"
  say "    the fw drop (S4) and the SAS 403s (if live) appear as deny/1 rows."
  result "credential asymmetry shown on both axes: network AND storage"
}

# ═══════════════════════════ ACT 4: TIMED RESTORE ═════════════════════════
phase_act4() {
  echo "════ [$(TS)] ACT 4 — S3: THE TIMED RESTORE DRILL (finale, target ≤30 min RTO) ════"
  STEP=0
  local SAS_FILE="${1:-/etc/rrb/m4-restore-read.sas}"
  local SNAPSHOT="${2:-}"
  local CUTOFF="${3:-}"

  narrate "\"We restore from the exact WORM copy that survived Act 2, onto the clean isolated restore VM — never onto compromised prod.\""

  step "Precondition: read-only SAS file on restore-01 (root-only, short-lived — sp=rl)"
  vmrun "$PEER_SUB" "SAS file check" "${RESTORE_VM[@]}" \
    "ls -la $SAS_FILE 2>/dev/null && echo SAS_FILE=present || echo SAS_FILE=MISSING"
  say "If MISSING: mint fresh (M2, out-of-band, per runbook):"
  say "  az storage container generate-sas --account-name strrbhub --name worm-backups"
  say "    --permissions rl --expiry <tomorrow> --https-only"
  say "  then: scp to restore-01:$SAS_FILE (chmod 600, root) — NEVER in chat or the repo."

  step "Select the snapshot to restore (default: newest prod-01 generation)"
  if [[ -z "$SNAPSHOT" ]]; then
    vmrun "$PEER_SUB" "latest prod-01 snapshot" "${RESTORE_VM[@]}" \
      "export HOME=/tmp; restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots 2>/dev/null | tail -2"
    say ">>> pass the 16-hex ID as arg 2 to this command, e.g.:"
    say "    demo-acts.sh act4 $SAS_FILE <snapshot-id> [cutoff]"
    result "snapshot not selected — stopping for operator choice"
    return 0
  fi
  say "selected snapshot: $SNAPSHOT (cutoff: ${CUTOFF:-<now>})"

  gate "START THE CLOCK — restore.sh runs now; the restore/1 stream is the RTO authority. Proceed?"
  step "LAUNCH restore.sh on restore-01 (restore/1 stream begins)"
  vmrun "$PEER_SUB" "restore.sh launch" "${RESTORE_VM[@]}" \
    "sudo bash -c 'read -r -s RRB_READ_SAS < $SAS_FILE; export RRB_READ_SAS; RRB_WORM_ACCOUNT=strrbhub RRB_WORM_CONTAINER=worm-backups RRB_WORM_PREFIX=prod-01 RRB_RESTORE_CUTOFF=\"${CUTOFF:-\$(date -u +%FT%TZ)}\" RRB_SNAPSHOT_ID=$SNAPSHOT RRB_RESTORE_TARGET=/srv/restore/target RRB_BASELINE_MANIFEST=/var/lib/rrb/baselines/app-01.sha256 RRB_RESTIC_PASSWORD_FILE=/etc/restic/prod-01.pwd bash /opt/rashomon/restore/restore.sh 2>&1 | tail -20'"

  step "Watch the restore/1 event stream (authoritative RTO)"
  vmrun "$PEER_SUB" "restore/1 stream" "${RESTORE_VM[@]}" \
    "tail -8 /var/lib/rrb/restore/restore-latest.jsonl 2>/dev/null | python3 -c '
import json,sys
for line in sys.stdin:
    r=json.loads(line)
    print(\" \", r.get(\"step\"), r.get(\"status\"), r.get(\"ts\",\"\"), \"files:\", r.get(\"files_done\",\"\"), \"/\", r.get(\"files_total\",\"\"))
'"
  narrate "\"Panel 4 on the dashboard shows this live — files_done/files_total and the elapsed timer, straight from the stream.\""

  step "Final verification line"
  vmrun "$PEER_SUB" "final report" "${RESTORE_VM[@]}" \
    "tail -3 /var/lib/rrb/restore/restore-latest.jsonl 2>/dev/null | python3 -c '
import json,sys
for line in sys.stdin:
    r=json.loads(line)
    if r.get(\"step\")==\"report\": print(\"REPORT:\", json.dumps(r))
'"
  narrate "\"Read the report line aloud: restored in XX min YY s (target ≤30 min), 100% SHA-256 verified from the WORM copy that survived the attack.\""
  result "restore drill complete — this is the finale number"
}

case "${1:-}" in
  act0) phase_act0 ;;
  act2) phase_act2 ;;
  act3) phase_act3 ;;
  act4) shift; phase_act4 "$@" ;;
  *)
    cat <<'USAGE'
demo-acts.sh — demo-day act runner (operator-gated; D-10: humans press the keys)

  act0                    green board: policy drift 0, timers, snapshots, dashboard
  act2                    WORM delete attempt from mgmt (EXPECT 409) + deny/alert watch
  act3                    fw drop attempt (EXPECT timeout) + SAS abuse (EXPECT 403s;
                          set RRB_DEMO_SAS env var for live SAS attempts — otherwise
                          prints the honest fixture-narration fallback)
  act4 [sas-file] [snapshot] [cutoff]
                          the timed restore drill on restore-01; run with no args to
                          see the latest snapshots first, then re-run with the choice

Pair with drill-full-cycle.sh (Act 1 + recovery). Every act prints its exact
commands, expected outcomes (EXPECT lines), and SAY cues for the presenter.
Destructive/graded moments are gated; --yes auto-confirms.
USAGE
    exit 1 ;;
esac
