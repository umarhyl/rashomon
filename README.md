# ラショウモン (らしょうもん) — Rashomon

**Ransomware-Ready Backup** — Final project, Idea 8, Network Security, ITS FTEIC, Odd Semester 2026/2027.

> A clean copy survives, and the restore is timed.

## What this is

A zoned backup architecture on Azure where **production never holds backup
credentials, backups are pulled and locked, and the restore is timed**:

- **5 VMs, one VNet** (`10.11.0.0/16`), subnets as zones: `fw-01`, `app-01`,
  `db-01`, `bkup-01`, `mgmt-01` (+ a per-drill restore VM in snet-mgmt).
- **Pull-only**: bkup-01 mounts prod trees read-only over sshfs (port 22 only)
  and restic backs up the local mount. Zero prod-initiated flows.
- **Locked copy**: Azure Blob WORM (container-level 30-day retention, locked
  once via Portal/ARM), written by a create-only SAS (`sp=c`).
- **Detection**: mgmt-01 evaluator pulls full-listing diffs of prod watched
  trees every ≤30 s — sole S1 verdict + alert authority (unsuppressible).
  On-host inotify sensor is telemetry only (cuttable).
- **Dashboard**: Flask + React (compiled assets) on `mgmt-01:8443`, pure
  local-file reader of `/var/lib/rrb/`, 5 s refresh. Flask supplies the policy
  clause via `lib/policy_render.py`; React compares it with the recorded alert
  text at render time and shows `MATCH` only on exact string equality. Node.js
  is needed only to build the frontend (`dash/frontend`).
- **Ansible** (M6): bootstrap, reset, rebuild-drill, `stop-all.sh` — never the
  live demo acts.

## Layout

```
schemas/    alert_record.json  restore_events.json  heartbeat.json  snapshots.json
lib/         policy_render.py  wire.py
tools/       touch_spammer.py  policy_sync.py  seed_fixture.py  sas_check.sh
services/    sensor/ evaluator/ poller_fwjournald/ poller_azactivity/ restic_wrapper/ abort_helper/
dash/        app.py (Flask API)  puller.py  frontend/ (React source)  static/ (compiled React assets)
restore/     restore.sh  events_emitter.sh
tests/       fixtures/  test_*.py
docs/        abort.md  files_layout.md  deny_format.md  runtime_manifest.md  runbook.md
policies/    alert_policy.txt  policy.md
ansible/     inventory  playbooks/  group_vars/
ops/         stop-all.sh  cost-ledger.csv
```

## Rules (frozen — see plans)

- **Policy-first**: `policies/policy.md` (P-1…P-7) is the single source of all
  alert text. `tools/policy_sync.py --check` must report drift 0 at every gate.
- **TDD**: every control gets a failing test in `tests/` before it is built.
- **Commits**: one behavior per commit, `type(scope): what [P-x] [E-yy]`.
  Each member commits as themselves — contribution is graded from git log.
- **Secrets never committed**: `*.pwd`, SAS strings, escrow material.
  `.gitignore` enforces.
- **Merge only at gates** (G0–G6). Branches: `m<N>-<area>`.

## Hand-in

Running Azure project · one PDF report · this private repo
(invite: `Arrizki16`).
