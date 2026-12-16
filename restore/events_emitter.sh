#!/usr/bin/env bash
# Emit a schema-valid restore/1 event (restore/events_emitter.sh).
# Usage: events_emitter.sh STEP STATUS [--detail TEXT] [--done N] [--total N]
set -euo pipefail

usage() {
  echo "usage: events_emitter.sh STEP STATUS [--detail TEXT] [--done N] [--total N]" >&2
  exit 2
}

[ "$#" -ge 2 ] || usage
STEP="$1"
STATUS="$2"
shift 2

case "$STEP" in
  verify-generations|select|azcopy-download|restic-restore|verify|report) ;;
  *) echo "invalid step: $STEP" >&2; exit 2 ;;
esac
case "$STATUS" in
  ok|fail|aborted|progress|start) ;;
  *) echo "invalid status: $STATUS" >&2; exit 2 ;;
esac

DETAIL=""
DONE=""
TOTAL=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --detail)
      [ "$#" -ge 2 ] || usage
      DETAIL="$2"
      shift 2
      ;;
    --done)
      [ "$#" -ge 2 ] || usage
      DONE="$2"
      shift 2
      ;;
    --total)
      [ "$#" -ge 2 ] || usage
      TOTAL="$2"
      shift 2
      ;;
    *) usage ;;
  esac
done

if [ -n "$DONE" ] && ! [[ "$DONE" =~ ^[0-9]+$ ]]; then
  echo "--done must be a non-negative integer" >&2
  exit 2
fi
if [ -n "$TOTAL" ] && ! [[ "$TOTAL" =~ ^[0-9]+$ ]]; then
  echo "--total must be a non-negative integer" >&2
  exit 2
fi
if [ "$STEP" = "verify" ] && [ "$STATUS" = "progress" ]; then
  [ -n "$DONE" ] && [ -n "$TOTAL" ] || {
    echo "verify progress requires --done and --total (files_total contract)" >&2
    exit 2
  }
fi
if { [ -n "$DONE" ] && [ -z "$TOTAL" ]; } || { [ -z "$DONE" ] && [ -n "$TOTAL" ]; }; then
  echo "--done and --total must be supplied together" >&2
  exit 2
fi

escape_json() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  s="${s//$'\n'/\\n}"
  s="${s//$'\r'/\\r}"
  s="${s//$'\t'/\\t}"
  printf '%s' "$s"
}

EVENTS_FILE="${RRB_EVENTS_FILE:-/var/lib/rrb/restore/restore-latest.jsonl}"
EVENTS_DIR="$(dirname "$EVENTS_FILE")"
if [ -n "$EVENTS_DIR" ] && [ "$EVENTS_DIR" != "." ]; then
  mkdir -p "$EVENTS_DIR"
fi

TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
RECORD="{\"schema\":\"restore/1\",\"step\":\"${STEP}\",\"status\":\"${STATUS}\",\"ts\":\"${TS}\""
if [ -n "$DONE" ]; then
  RECORD="${RECORD},\"files_done\":${DONE}"
fi
if [ -n "$TOTAL" ]; then
  RECORD="${RECORD},\"files_total\":${TOTAL}"
fi
if [ -n "$DETAIL" ]; then
  RECORD="${RECORD},\"detail\":\"$(escape_json "$DETAIL")\""
fi
RECORD="${RECORD}}"

printf '%s\n' "$RECORD" >> "$EVENTS_FILE"
