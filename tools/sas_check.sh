#!/usr/bin/env bash
set -euo pipefail

# tools/sas_check.sh (M2, P-2/P-3)
# Checks SAS scope/TTL and provides a dry-run wrapper for azcopy.
# - Reads SAS from an env var (name given by --sas-env) or a root-only file.
# - NEVER prints the SAS value.
# - Refuses any operation targeting a container named "worm-backups" (real target)
#   in dry-run mode unless explicitly allowed for the specific gate case (this
#   script's dry-run refuses worm-backups always; gate scripts handle real checks).

usage() {
  cat >&2 <<'EOF'
Usage:
  sas_check.sh check-sas --sas-env NAME [--max-ttl-seconds N] [--now-epoch EPOCH]
  sas_check.sh dry-run --container-url-env NAME --sas-env NAME [--azcopy-bin BIN] [--src DIR] [--method copy|sync]

Secrets are read from env vars / file paths, never printed.
EOF
  exit 2
}

die() { echo "sas_check: ERROR: $*" >&2; exit 1; }
info() { echo "sas_check: $*" >&2; }

mask_sas() {
  # show only safe fields
  local sas="$1"
  local sp sr se
  sp=$(printf '%s' "$sas" | tr '&' '\n' | sed -n 's/^sp=//p' | head -1)
  sr=$(printf '%s' "$sas" | tr '&' '\n' | sed -n 's/^sr=//p' | head -1)
  se=$(printf '%s' "$sas" | tr '&' '\n' | sed -n 's/^se=//p' | head -1)
  echo "sp=${sp:-<missing>} sr=${sr:-<missing>} se=${se:-<missing>} sig=<redacted>"
}

get_env_value() {
  local name="$1"
  if [ -z "$name" ]; then die "empty env var name"; fi
  if ! printenv "$name" >/dev/null 2>&1; then
    die "required env var is not set: $name"
  fi
  printenv "$name"
}

parse_kv() {
  local sas="$1" key="$2"
  # SAS may start with '?'
  sas="${sas#\?}"
  printf '%s' "$sas" | tr '&' '\n' | sed -n "s/^${key}=//p" | head -1
}

epoch_from_iso() {
  # expects UTC like 2026-12-14T09:00:00Z
  local ts="$1"
  ts="${ts//%3A/:}"
  ts="${ts//%3a/:}"
  if [ -z "$ts" ]; then echo ""; return 0; fi
  date -u -d "$ts" +%s 2>/dev/null || python3 - "$ts" <<'PY' 2>/dev/null || true
import sys, datetime
ts=sys.argv[1]
# handle Z
if ts.endswith('Z'):
    ts=ts[:-1]+'+00:00'
dt=datetime.datetime.fromisoformat(ts)
print(int(dt.timestamp()))
PY
}

check_sas() {
  local sas_env="" max_ttl="" now_epoch=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --sas-env) sas_env="$2"; shift 2;;
      --max-ttl-seconds) max_ttl="$2"; shift 2;;
      --now-epoch) now_epoch="$2"; shift 2;;
      *) die "unknown arg: $1";;
    esac
  done
  [ -n "$sas_env" ] || die "--sas-env required"
  [ -n "$max_ttl" ] || die "--max-ttl-seconds required"

  local sas
  sas=$(get_env_value "$sas_env")
  [ -n "$sas" ] || die "SAS value is empty"

  local sp sr se
  sp=$(parse_kv "$sas" "sp")
  sr=$(parse_kv "$sas" "sr")
  se=$(parse_kv "$sas" "se")

  info "checking SAS (masked): $(mask_sas "$sas")"

  [ "$sp" = "c" ] || die "SAS sp must be exactly 'c' (create-only); got '${sp:-<missing>}'"
  [ "$sr" = "c" ] || die "SAS sr must be 'c' (container); got '${sr:-<missing>}'"
  [ -n "$se" ] || die "SAS se (expiry) is required"

  local se_epoch now
  se_epoch=$(epoch_from_iso "$se")
  [ -n "$se_epoch" ] || die "could not parse se expiry: $se"

  if [ -n "$now_epoch" ]; then
    now="$now_epoch"
  else
    now=$(date -u +%s)
  fi

  if [ "$se_epoch" -le "$now" ]; then
    die "SAS is expired (se <= now)"
  fi

  local ttl
  ttl=$(( se_epoch - now ))
  if [ "$ttl" -gt "$max_ttl" ]; then
    die "SAS TTL too long: ${ttl}s > ${max_ttl}s"
  fi

  info "OK: create-only container SAS, TTL ${ttl}s within limit ${max_ttl}s"
}

container_name_from_url() {
  local url="$1"
  # strip query
  url="${url%%\?*}"
  # last path component
  printf '%s' "$url" | awk -F/ '{print $NF}'
}

dry_run() {
  local container_url_env="" sas_env="" azcopy_bin="azcopy" src="." method="copy"
  while [ $# -gt 0 ]; do
    case "$1" in
      --container-url-env) container_url_env="$2"; shift 2;;
      --sas-env) sas_env="$2"; shift 2;;
      --azcopy-bin) azcopy_bin="$2"; shift 2;;
      --src) src="$2"; shift 2;;
      --method) method="$2"; shift 2;;
      *) die "unknown arg: $1";;
    esac
  done
  [ -n "$container_url_env" ] || die "--container-url-env required"
  [ -n "$sas_env" ] || die "--sas-env required"

  local url sas
  url=$(get_env_value "$container_url_env")
  sas=$(get_env_value "$sas_env")
  [ -n "$url" ] || die "container URL is empty"
  [ -n "$sas" ] || die "SAS is empty"

  local cname
  cname=$(container_name_from_url "$url")
  if [ "$cname" = "worm-backups" ]; then
    die "refusing to run against real container 'worm-backups' (use scratch container only)"
  fi

  case "$method" in
    copy|sync) ;;
    *) die "unsupported method: $method (allowed: copy|sync)";;
  esac

  info "dry-run: method=$method container=$cname (SAS redacted)"
  info "NOTE: azcopy sync with sp=c (create-only) is UNVERIFIED because sync may enumerate destination; prefer copy with --overwrite=false."

  # Pass SAS to child via environment only (never argv). Stub/real wrapper can read RRB_SAS_VALUE.
  # For real azcopy, callers should prefer azcopy's env/login mechanisms; this dry-run uses a stub in tests.
  RRB_SAS_VALUE="$sas" "$azcopy_bin" "$method" --dry-run "$src" "$url" >/dev/null 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then
    die "azcopy dry-run failed (rc=$rc) for method=$method"
  fi
  info "OK: dry-run completed (method=$method, container=$cname)"
}

main() {
  if [ $# -lt 1 ]; then usage; fi
  local cmd="$1"; shift
  case "$cmd" in
    check-sas) check_sas "$@";;
    dry-run) dry_run "$@";;
    -h|--help) usage;;
    *) usage;;
  esac
}

main "$@"
