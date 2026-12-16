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
  RRB_RESTORE_CUTOFF \
  RRB_WORM_PREFIX \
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

if ! python3 -c '
import os, sys
from datetime import datetime, timezone
from urllib.parse import parse_qs
try:
    fields = parse_qs(os.environ["RRB_READ_SAS"].lstrip("?"), keep_blank_values=True)
    expiry = datetime.fromisoformat(fields["se"][0].replace("Z", "+00:00"))
    valid = (fields.get("sp") == ["rl"] and fields.get("sr") == ["c"]
             and len(fields["se"]) == 1 and expiry.tzinfo is not None
             and expiry > datetime.now(timezone.utc))
except (KeyError, ValueError, IndexError):
    valid = False
sys.exit(0 if valid else 1)
'; then
  echo "restore: SAS must have unexpired sp=rl and container scope" >&2
  exit 2
fi

SNAPSHOT="$RRB_SNAPSHOT_ID"
TARGET="$RRB_RESTORE_TARGET"
MANIFEST="$RRB_BASELINE_MANIFEST"
RESTIC_BIN="${RRB_RESTIC_BIN:-restic}"
RESTORE_DIR="${RRB_RESTORE_DIR:-/srv/restore}"
REPO_DIR="${RRB_LOCAL_REPO:-$RESTORE_DIR/restic/prod-01}"
RTO_TARGET_S="${RRB_RTO_TARGET_S:-1800}"
PROGRESS_EVERY="${RRB_PROGRESS_EVERY:-25}"

export RRB_LOCAL_REPO="$REPO_DIR"

mkdir -p "$(dirname "$EVENTS_FILE")"
exec 9>"${EVENTS_FILE}.lock"
flock -n 9 || { echo "restore: another run is active" >&2; exit 1; }
: > "$EVENTS_FILE"

RTO_START="$(date +%s)"

"${EMITTER[@]}" azcopy-download start --detail "Downloading individual blob versions from locked copy"
if ! python3 "$SCRIPT_DIR/blobs.py"; then
  "${EMITTER[@]}" azcopy-download fail --detail "Versioned blob reconstruction failed"
  exit 1
fi
"${EMITTER[@]}" azcopy-download ok --detail "Downloaded versioned repository"

"${EMITTER[@]}" verify-generations start --detail "Checking reconstructed repository"
if ! "$RESTIC_BIN" -r "$REPO_DIR" --password-file "$RRB_RESTIC_PASSWORD_FILE" check >/dev/null; then
  "${EMITTER[@]}" verify-generations fail --detail "Restic repository check failed"
  exit 1
fi
SNAPSHOTS_FILE="$(mktemp)"
trap 'rm -f -- "$SNAPSHOTS_FILE"' EXIT
if ! "$RESTIC_BIN" -r "$REPO_DIR" --password-file "$RRB_RESTIC_PASSWORD_FILE" snapshots --json --no-lock > "$SNAPSHOTS_FILE"; then
  "${EMITTER[@]}" verify-generations fail --detail "Could not read snapshots"
  exit 1
fi
if ! python3 -c 'import json,sys; rows=json.load(open(sys.argv[1], encoding="utf-8")); sys.exit(0 if isinstance(rows,list) and len(rows)>=2 else 1)' "$SNAPSHOTS_FILE"; then
  "${EMITTER[@]}" verify-generations fail --detail "Fewer than two snapshots"
  exit 1
fi
"${EMITTER[@]}" verify-generations ok --detail "Repository check passed; at least two snapshots available"
"${EMITTER[@]}" select start --detail "Selecting explicit restic snapshot"
if ! RESTORED_SUBDIR="$(python3 "$SCRIPT_DIR/blobs.py" --snapshot-tree "$SNAPSHOTS_FILE" "$SNAPSHOT")"; then
  "${EMITTER[@]}" select fail --detail "Snapshot missing, ambiguous, or has unsupported source paths"
  exit 1
fi
"${EMITTER[@]}" select ok --detail "Selected snapshot $SNAPSHOT"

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
  actual="$(sha256sum "$TARGET/$RESTORED_SUBDIR/$rel" 2>/dev/null | awk '{print $1}')" || actual=""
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
