# AGENTS.md — working guide for AI coding agents (and humans)

You are working on **Rashomon**: Idea 8 "Ransomware-Ready Backup" —
Network Security (ET234302) final project. Two plan documents live in
`docs/*.docx` (master plan + software-layer plan). This file is the
condensed, machine-facing contract. When this file and the DOCX plans
disagree, **the DOCX plans win** — then fix this file.

## Hard rules (violations are project incidents)

1. **TDD law**: every control gets a failing test in `tests/` BEFORE the
   control is built. A feature commit without its red→green test pair
   gets reverted.
2. **Policy is frozen**: `policies/policy.md` (P-1..P-7) and
   `policies/alert_policy.txt` must NOT be edited after D0 sign-off.
   Alert text is ONLY produced by `lib/policy_render.py` — never
   hand-write or re-parse policy text in code.
3. **Secrets never committed**: `*.pwd`, SAS strings, keys, escrow
   material. `.gitignore` enforces; do not work around it.
4. **Port 873 does not exist in this project.** rsync is not in the
   stack. All pulls are SSH (22) or HTTPS (443). Any rule/script mentioning
   873 is a bug.
5. **Zero prod-initiated network flows.** Prod listens on 22 only. Any
   new listener on app-01/db-01 breaks policy P-1.
6. **Commits**: one behavior per commit, format
   `type(scope): what [P-x] [E-yy]`. Commit as the human who owns the
   work — never commit for another member (contribution is graded
   from git log).
7. **Never cut from the never-cut list**: mgmt evaluator, abort helper,
   policy-sync, restore timing. Cut order for everything else is
   sparkline → triple-flash → DENIED panel → dashboard extras →
   dashboard → prod sensor → Windows coverage (see software-layer plan §6).

## Architecture invariants (frozen — do not relitigate)

- 5 VMs, one VNet `10.11.0.0/16`; zones = subnets. fw-01 runs **nftables**
  (named-set zones, `saddr/daddr` — single fw NIC is deliberate).
- **Detection authority = mgmt-01 evaluator** (full-listing diff pulls
  ≤30 s over restricted read-only SSH). The prod sensor is optional
  telemetry, never the verdict source.
- **Abort** = ABORT flag pre-flight/between-batches + mgmt issues
  `systemctl stop/mask` on bkup + restic atomicity. No sudoers NOPASSWD.
- **Backup** = sshfs read-only bridge on bkup-01; restic backs up the
  local mount. NO forget/prune during the demo window (append-only regime).
- **Locked copy** = Azure Blob WORM (container-level 30 d, locked once via
  Portal/ARM — SAS cannot lock). Copy SAS is `sp=c` (create only).
- **Dashboard** = Flask API + React compiled assets, pure local file reader
  of `/var/lib/rrb/` (see `docs/files_layout.md`); `dash/puller.py` is the
  only network component. React replaces Jinja (D-19, PRD §6.4, issue #5):
  5 s refresh, `MATCH` computed in the browser by string comparison against
  the clause supplied by `lib/policy_render.py`.
- **Ansible** = bootstrap/config/reset/rebuild only, from mgmt-01,
  SSH-only. NEVER the live demo acts. Fallback for every playbook:
  `docs/runbook.md`.
- Schemas in `schemas/` are contracts. Producers emit them verbatim;
  the dashboard renders only schema-shaped records.

## Commands

```bash
python3 -m pytest tests/ -v        # run all tests
python3 -m compileall -q lib services tools tests dash   # syntax check
python3 tools/policy_sync.py --check                # render-vs-policy drift (must be 0)
cd dash/frontend && npm test && npm run build       # React tests + static assets
```

All test/validate commands must pass without Azure credentials — tests run
against `tests/fixtures/`. Anything requiring live infra is a gate-day
procedure (see `docs/runbook.md`), not a unit test.

## Repo map (what lives where)

```
schemas/    JSON contracts: alert/1, restore/1, hb/1, snap/1
policies/   FROZEN policy.md + alert_policy.txt (single alert-text source)
lib/        policy_render.py, wire.py (shared by everything)
services/   sensor/ evaluator/ pollers/ restic_wrapper/ abort_helper/
dash/       Flask API (app.py) + puller.py + React frontend/ -> static/ (mgmt-01)
restore/    restore.sh + events_emitter.sh (restore/1 RTO stream)
ansible/    M6 playbooks; inventory.ini
ops/        stop-all.sh, cost ledger
tests/      red-first tests + golden fixtures
docs/       plan DOCX, abort contract, runbook, manifest, formats
evidence/   E-REGISTER.md (P-7 audit trail)
```

## Open decisions (see docs/runtime_manifest.md)

- restic version pin (apt 0.16.x vs static 0.17.x) — M2, D0
- sensor inotify mechanism (inotifywait subprocess vs ctypes) — M3, D0

## Working style for agents in this repo

- Prefer the smallest change that makes the red test green.
- Read `docs/DECISIONS.md` before proposing anything architectural —
  most "obvious improvements" were adversarially rejected for reasons.
- New cross-component data = new schema file + contract test first.
- Do not invent new VMs, ports, or daemons. The topology is fixed.
- When a task mentions a policy clause, cite it in the commit `[P-x]`.
