#!/usr/bin/env bash
# Rashomon timed restore pipeline (P-6). Runs on the clean, isolated restore
# host. Emits the authoritative restore/1 event stream. Secrets arrive only
# via environment variables (fresh read-only sp=rl SAS, never committed).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EMITTER=(bash "$SCRIPT_DIR/events_emitter.sh")

EVENTS_FILE="${RRB_EVENTS_FILE:-/var/lib/rrb/restore/restore-latest.jsonl}"
export RRB_EVENTS_FILE="$EVENTS_FILE"

missing=0
for var in \
  RRB_READ_SAS \
  RRB_BLOB_VERSION_ID \
  RRB_SNAPSHOT_ID \
  RRB_RESTORE_TARGET \
  RRB_BASELINE_MANIFEST \
  RRB_RESTIC_PASSWORD_FILE \
  RRB_WORM_ACCOUNT \
  RRB_WORM_CONTAINER
do
  if [ -z "${!var:-}" ]; then
    echo "restore: missing required environment variable $var" >&2
    missing=1
  fi
done
if [ "$missing" -ne 0 ]; then
  exit 2
fi

case "$RRB_READ_SAS" in
  *sp=rl*) ;;
  *)
    echo "restore: RRB_READ_SAS must be a fresh read-only SAS with sp=rl" >&2
    exit 2
    ;;
esac

if [ "$RRB_BLOB_VERSION_ID" = "latest" ]; then
  echo "restore: select an explicit version id, never the attacker-mutable 'latest' pointer" >&2
  exit 2
fi

ACCOUNT="$RRB_WORM_ACCOUNT"
CONTAINER="$RRB_WORM_CONTAINER"
PREFIX="${RRB_WORM_PREFIX:-restic/prod-01}"
VERSION="$RRB_BLOB_VERSION_ID"
SNAPSHOT="$RRB_SNAPSHOT_ID"
TARGET="$RRB_RESTORE_TARGET"
MANIFEST="$RRB_BASELINE_MANIFEST"
SAS="${RRB_READ_SAS#?}"

AZ_BIN="${RRB_AZ_BIN:-az}"
AZCOPY_BIN="${RRB_AZCOPY_BIN:-azcopy}"
RESTIC_BIN="${RRB_RESTIC_BIN:-restic}"
RESTORE_DIR="${RRB_RESTORE_DIR:-/srv/restore}"
REPO_DIR="${RRB_LOCAL_REPO:-$RESTORE_DIR/restic/prod-01}"
RTO_TARGET_S="${RRB_RTO_TARGET_S:-1800}"
PROGRESS_EVERY="${RRB_PROGRESS_EVERY:-25}"

export AZCOPY_JOB_PLAN_LOCATION="${AZCOPY_JOB_PLAN_LOCATION:-/tmp/azcopy}"
export AZCOPY_LOG_LOCATION="${AZCOPY_LOG_LOCATION:-/tmp/azcopy}"
mkdir -p "$AZCOPY_JOB_PLAN_LOCATION" "$AZCOPY_LOG_LOCATION"

RTO_START="$(date +%s)"

"${EMITTER[@]}" verify-generations start --detail "Checking locked WORM copy generations"
versions="$("$AZ_BIN" storage blob list \
  --account-name "$ACCOUNT" \
  --container-name "$CONTAINER" \
  --prefix "$PREFIX" \
  --include v \
  --sas-token "$SAS" \
  --query "[?versionId].versionId" -o tsv 2>/dev/null | sort -u | sed '/^$/d' | wc -l | tr -d ' ')" || {
  "${EMITTER[@]}" verify-generations fail --detail "Could not list locked copy versions"
  exit 1
}
if [ "$versions" -lt 2 ]; then
  "${EMITTER[@]}" verify-generations fail --detail "Fewer than 2 locked versions confirmed"
  exit 1
fi
"${EMITTER[@]}" verify-generations ok --detail "$versions locked versions confirmed"

"${EMITTER[@]}" select start --detail "Selecting explicit blob version and snapshot"
"${EMITTER[@]}" select ok --detail "Selected version $VERSION for snapshot $SNAPSHOT"

"${EMITTER[@]}" azcopy-download start --detail "Downloading selected version from locked copy"
mkdir -p "$REPO_DIR"
SOURCE_URL="https://${ACCOUNT}.blob.core.windows.net/${CONTAINER}/${PREFIX}?${SAS}&versionid=${VERSION}"
if ! "$AZCOPY_BIN" copy "$SOURCE_URL" "$REPO_DIR" --recursive --overwrite=false >/dev/null; then
  "${EMITTER[@]}" azcopy-download fail --detail "azcopy download failed"
  exit 1
fi
"${EMITTER[@]}" azcopy-download ok --detail "Downloaded locked copy version $VERSION"

"${EMITTER[@]}" restic-restore start --detail "Restoring snapshot $SNAPSHOT to clean restore target"
if ! "$RESTIC_BIN" -r "$REPO_DIR" --password-file "$RRB_RESTIC_PASSWORD_FILE" \
  restore "$SNAPSHOT" --target "$TARGET" >/dev/null; then
  "${EMITTER[@]}" restic-restore fail --detail "restic restore failed"
  exit 1
fi
"${EMITTER[@]}" restic-restore ok --detail "Restored snapshot $SNAPSHOT to clean isolated host"

"${EMITTER[@]}" verify start --detail "Comparing SHA-256 checksums against anchored baseline"
total="$(sed '/^[[:space:]]*$/d' "$MANIFEST" | wc -l | tr -d ' ')"
if [ "$total" -eq 0 ]; then
  "${EMITTER[@]}" verify fail --detail "Baseline manifest is empty"
  exit 1
fi
done_count=0
matched=0
while IFS= read -r line; do
  [ -n "$line" ] || continue
  expected="${line%%  *}"
  rel="${line#*  }"
  actual="$(sha256sum "$TARGET/$rel" 2>/dev/null | awk '{print $1}')" || actual=""
  done_count=$((done_count + 1))
  if [ "$actual" = "$expected" ]; then
    matched=$((matched + 1))
  fi
  if [ $((done_count % PROGRESS_EVERY)) -eq 0 ] || [ "$done_count" -eq "$total" ]; then
    pct=$((done_count * 100 / total))
    "${EMITTER[@]}" verify progress --done "$done_count" --total "$total" --detail "${pct}% verified"
  fi
done < "$MANIFEST"
if [ "$matched" -ne "$total" ]; then
  "${EMITTER[@]}" verify fail --done "$matched" --total "$total" \
    --detail "$matched/$total checksums matched"
  exit 1
fi
"${EMITTER[@]}" verify ok --done "$matched" --total "$total" \
  --detail "$matched/$total checksums matched (100%)"

elapsed=$(( $(date +%s) - RTO_START ))
minutes=$((elapsed / 60))
seconds=$((elapsed % 60))
if [ "$elapsed" -gt "$RTO_TARGET_S" ]; then
  "${EMITTER[@]}" report fail --detail "RTO ${minutes}m ${seconds}s exceeded target <=30m"
  exit 1
fi
"${EMITTER[@]}" report ok --detail "RTO ${minutes}m ${seconds}s (target <=30m), 100% verified"
