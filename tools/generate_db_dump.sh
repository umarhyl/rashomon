#!/usr/bin/env bash
set -euo pipefail

# Generate a DB dump (or synthetic stand-in) into the watched dumps dir (M2).
# DB type on db-01 is unknown (PRD Q-1 open). DUMP_CMD can be provided by the
# operator. Default creates a deterministic synthetic .sql dump so the pipeline
# can be exercised without DB-specific assumptions.

usage() {
  cat >&2 <<'EOF'
Usage: generate_db_dump.sh --out-dir DIR [--name NAME]
Env:
  RRB_DUMP_CMD  Optional shell command to produce dump to stdout.
EOF
  exit 2
}

OUT_DIR=""
NAME="db-dump-$(date -u +%Y%m%dT%H%M%SZ).sql"
while [ $# -gt 0 ]; do
  case "$1" in
    --out-dir) OUT_DIR="$2"; shift 2;;
    --name) NAME="$2"; shift 2;;
    -h|--help) usage;;
    *) echo "unknown arg: $1" >&2; usage;;
  esac
done
[ -n "$OUT_DIR" ] || usage
mkdir -p "$OUT_DIR"
out="$OUT_DIR/$NAME"

if [ -n "${RRB_DUMP_CMD:-}" ]; then
  # Operator-provided command; runs as-is. Command must write SQL to stdout.
  # shellcheck disable=SC2086
  bash -lc "$RRB_DUMP_CMD" > "$out"
else
  cat > "$out" <<'SQL'
-- RRB synthetic DB dump (deterministic placeholder)
-- Real DB dump command not configured (PRD Q-1). Replace with real dump.
BEGIN;
CREATE TABLE IF NOT EXISTS rrb_demo (id INTEGER PRIMARY KEY, note TEXT);
INSERT INTO rrb_demo (id, note) VALUES (1, 'synthetic baseline row');
COMMIT;
SQL
fi

chmod 0644 "$out"
echo "dump written: $out"
