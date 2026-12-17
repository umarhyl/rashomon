# Demo Script v0 — Rashomon (Acts 0–5)

**Version:** v0 (D0 skeleton — refine timings after Rehearsal #1 on D4 and dry run on D6)
**Director / Editor:** M5 (`@queenta-wijaya`)
**Core Storyline:** *"One bad afternoon, told in order"* — **A clean copy survives, and the restore is timed.**
**Rule:** Live demo acts run **by hand** (or planned helper scripts), **never** via Ansible playbooks. All 6 members must be able to explain every Act on demand (verified at D5 G5).

---

## Timing & Speaker Overview

| Act | Scenario / Card | Lead Speaker | Support | Target Duration | Cumulative |
|-----|-----------------|--------------|---------|-----------------|------------|
| **Act 0** | Baseline & Architecture Framing | M5 (narrative) + M1 (zones) | M2, M4 | 2.5 min | 2.5 min |
| **Act 1** | **S1** — Ransomware hits `app-01` | M3 (attack + detect) | M2 (abort), M4 (dash) | 3.5 min | 6.0 min |
| **Act 2** | **S2** — Delete the backups (WORM) | M2 (WORM) + M3 (alert) | M4 (DENIED panel) | 2.5 min | 8.5 min |
| **Act 3** | **S4** — Backup account abuse | M1 (`fw-01`) + M2 (`sp=c`) | M3 (pollers) | 3.0 min | 11.5 min |
| **Act 4** | **S3** — Timed Restore Drill (finale) | M4 (restore + dash) | M2 (baseline), M6 (ops) | 10–15 min (max ≤30 min RTO) | ~24.0 min |
| **Act 5** | Debrief Table & Scope Limitations | M5 (receipt + Q&A lead) | All (M1–M6) | 2.5 min | ~26.5 min |

> Note: If the graded presentation slot is shorter than the live restore, Act 4's `azcopy-download` / `restic-restore` runs live on screen while M5/M6 narrate architecture & rebuildability, keeping total wall-clock within slot while the `restore/1` stream records authoritative RTO.

---

## Pre-Demo Checklist (30 min before demo)

- [ ] Boot all 5 VMs (`fw-01`, `app-01`, `db-01`, `bkup-01`, `mgmt-01`) + pre-created clean restore VM from clean checkpoint snapshot.
- [ ] Verify `chrony` sync on `mgmt-01` (clock authority).
- [ ] Run `python3 tools/policy_sync.py --check` → confirm **0 drift**.
- [ ] Confirm ≥2 clean generations in `restic snapshots --json` and on dashboard (`mgmt-01:8443`).
- [ ] Open terminals: (1) `app-01` app user, (2) `mgmt-01` evaluator/az-cli, (3) `bkup-01` wrapper/status, (4) clean restore VM, plus browser showing Dashboard (`https://mgmt-01:8443`).

---

## Act 0 — Baseline (2.5 min)

**Goal:** Prove the system is healthy, zoned, pull-only, and anchored before anything goes wrong.

1. **M5 (Intro — 30 s):** Introduce Rashomon (*"A clean copy survives, and the restore is timed"*). State that every control maps to frozen policies `P-1..P-7` and every alert renders verbatim policy text.
2. **M1 (Zones — 45 s):** Briefly show the zoned topology — hub VNet `10.11.0.0/16` (fw/app/db) + peer VNet `10.12.0.0/16` (bkup/mgmt/restore) joined by cross-subscription peering (D-11), with symmetric UDRs routing ALL inter-zone traffic through `fw-01` (`nftables` named sets). Emphasize: **zero prod-initiated flows**, port 22 only (no rsync/873).
3. **M2 + M4 (Healthy Backup & Dashboard — 75 s):**
   - Show live app / `/srv/pubfiles` on `app-01` and the anchored Act-0 `sha256sum` baseline manifest (`[E-08]`).
   - Show Dashboard Panel 1: **≥2 clean backup generations**, RPO 24 h stated aloud, WORM container (`worm-backups`, 30-day locked retention) active.
   - Show `tools/policy_sync.py --check` = 0 drift (`[E-19]`).

---

## Act 1 — S1: Ransomware Hits Production (3.5 min)

**Goal:** Show unsuppressible mgmt-zone detection (≤120 s), verbatim `P-5a` alert, and fail-safe backup abort + quarantine (`P-5c`).

1. **M3 (Launch sanctioned demo strains — 60 s):**
   - State aloud the honest scope of `cryptlock_lite.py`: AES-256-GCM on `/srv/pubfiles`, renames to `*.cryptlock`, drops `README_DEMO.txt` (*SANCTIONED CLASS-PROJECT DEMO STRAIN*). No persistence, no C2, no lateral movement, no anti-analysis.
   - Run `cryptlock_lite.py` as app user on `app-01` (>200 files modified).
   - Run `dbdump_shred_lite.py` on `db-01` (same safety envelope, pinned to `/srv/dbdumps`) — attack BOTH watched trees.
2. **M3 + M4 (Detection & Alert — 100 s):**
   - Point to Dashboard Panel 2 (change-rate sparkline crossing the 200-files/10-min policy red line for app-01) and Panel 3 (Alert Feed).
   - **The honest asymmetry (D-21), say it out loud:** db-01's watched tree holds 3 dump files — its ~8 change events are correctly BELOW the 200/10-min threshold. The change-rate stream carries BOTH VMs (dual monitoring is live), and the evaluator refusing to fire on 8 changes is the system NOT being a noise machine: an admin rotating two dumps must never trigger a ransomware response.
   - Highlight: detection authority is `mgmt-01` evaluator pulling full-listing diffs every ≤30 s (not a killable prod daemon).
   - Show `P-5a` `mass-change` alert arriving within ≤120 s with **verbatim policy text** and **MATCH ✓** (`[E-11]`).
3. **M2 (Fail-safe Abort — 75 s):**
   - Show ABORT flag + `systemctl stop/mask` on `bkup-01` halting the backup job before encrypted files overwrite the latest clean generation (`[E-12]`).
   - Run `restic snapshots --json` → confirm **≥2 clean generations** remain intact (`[E-09]`).

---

## Act 2 — S2: Attackers Try to Delete the Backups (2.5 min)

**Goal:** Prove that even with backup credentials, the locked WORM copy cannot be deleted or overwritten (`P-2`), and the attempt itself triggers an alert (`P-5a`).

1. **M2 (Attempt deletion — 60 s):**
   - From `mgmt-01`, run `az storage blob delete` against a blob inside `worm-backups`.
   - Show the storage-layer denial: **HTTP 409 `BlobImmutableDueToPolicy`** (`[E-07]`). Explain why WORM is container-level 30-day locked via Portal/ARM (not a root-owned directory on `bkup-01`).
2. **M3 + M4 (Denial Evidence & Alert — 90 s):**
   - Show the Azure Blob resource logs via Log Analytics poller recording a `deny/1` row (`S2`) and emitting the `P-5a` `blob-delete-attempt` alert on the dashboard (`[E-13]`).
   - Key takeaway spoken aloud: *"The attack is both futile and visible."*

---

## Act 3 — S4: Backup Account & Network Abuse (3.0 min)

**Goal:** Prove credential asymmetry (`P-1`, `P-3`) — compromised prod cannot reach `bkup-01`, and the copy SAS (`sp=c`) cannot read, list, or delete.

1. **M1 (Network drop — 75 s):**
   - From `app-01`, attempt SSH (`ssh bkup-01`) toward the backup zone.
   - Show connection timeout/drop enforced by `fw-01` nftables (`DROP_PROD_TO_BKUP`), logged in `fw-01` journald → pulled into `deny/1` (`S4`) + `P-5a` `fw-drop` alert (`[E-03]`, `[E-14]`).
   - State aloud: *pull-only means `bkup-01` initiates NEW on port 22; prod-initiated NEW hits explicit logged drop.*
2. **M2 + M3 (SAS scope abuse — 105 s):**
   - Attempt to list/read/delete blobs using the backup copy SAS (`sp=c`, create-only) from outside `bkup-01`.
   - Show **HTTP 403 `AuthorizationPermissionMismatch`** and `tools/sas_check.sh` verification (`[E-04]` covers the scratch validation; live dry-run evidence per M2's register rows).
   - Show the SAS denial in the DENIED panel (`deny/1` row). **Note:** the `credential-abuse` alert type has no live emitter yet (M3 backlog, issue #4 — F-06/P-5a require it); narrate from the golden fixture (`tests/fixtures/alerts/credential-abuse.json`, rendered by the dashboard) and state its live-emitter status honestly. If M3 lands the emitter before demo day, show the live alert instead.

---

## Act 4 — S3: The Timed Restore Drill (Finale — 10–15 min, Target ≤30 min RTO)

**Goal:** Prove recovery from the exact WORM copy that survived Act 2 onto a clean, isolated restore host, with measured RTO ≤30 min and 100% SHA-256 checksum match (`P-6`).

1. **M4 (Start restore — 60 s):**
   - Point to the clean, isolated restore VM in `snet-mgmt` (explain why we do NOT restore directly onto compromised `app-01`).
   - Mint/use fresh read-only SAS (`sp=rl`) scoped to `worm-backups`.
   - Start `restore/restore.sh` — `restore/1` event stream begins (`verify-generations` → `select` → `azcopy-download` → `restic-restore` → `verify` → `report`).
2. **M4 + M6 (Live progress & Ops context — during download/restore):**
   - Show Dashboard Panel 4 updating live (`files_done / files_total` and elapsed timer from authoritative `restore/1` timestamps).
   - M6 briefly notes rebuildability (`rebuild-bkup.yml` drill + off-repo password escrow) and cost discipline (`stop-all.sh`).
3. **M4 + M2 (Verification & Final Number — 90 s):**
   - Watch `verify` phase reach **100% SHA-256 match** against the Act-0 baseline manifest (`[E-08]`).
   - Read the final `report` line aloud: *"Restored in XX min YY sec (target ≤30 min), 100% verified from the WORM copy that survived Act 2"* (`[E-15]`).

---

## Act 5 — Debrief Table & Honest Limitations (2.5 min)

**Goal:** Close the loop with the Accuracy-points receipt table and state known scope limits transparently.

1. **M5 (Debrief Receipt Table — 90 s):** Present the live summary table:

| Card | Act | Alert Emitted | Policy Clause | Outcome | Evidence |
|------|-----|---------------|---------------|---------|----------|
| **S1** | Act 1 | `mass-change` (+ `sensor-offline` if killed) | `P-5a`, `P-5b`, `P-5c` | Detected ≤120 s; backup aborted & quarantined; ≥2 clean gens kept | `[E-09]`, `[E-11]`, `[E-12]` |
| **S2** | Act 2 | `blob-delete-attempt` | `P-2`, `P-5a`, `P-5b` | WORM HTTP 409 denied; attempt logged & alerted | `[E-07]`, `[E-13]` |
| **S4** | Act 3 | `fw-drop` (live), `credential-abuse` (fixture until M3 emitter lands) | `P-1`, `P-3`, `P-5a` | `fw-01` dropped prod→bkup; `sp=c` SAS denied read/delete | `[E-03]`, `[E-14]` |
| **S3** | Act 4 | `restore/1` event stream | `P-6`, `P-7` | Restored to clean host ≤30 min RTO; 100% SHA-256 verified | `[E-08]`, `[E-15]` |

2. **M5 (Stated Scope Limitations — 60 s):**
   - Low-and-slow ransomware below 200 files / 10 min is outside threshold scope.
   - RPO is 24 hours by policy (not continuous CDP).
   - Just-in-time (JIT) elevation is unavailable on Azure for Students (documented under `P-4`; mitigated by MFA for all 6 members).
   - Open floor for per-member Q&A (all 6 members ready to answer on any Act).

---

## Standing Fallbacks (if live infra hiccups)

- **Dashboard down:** Show raw JSONL files under `/var/lib/rrb/` + terminal outputs (pollers and evaluator run independently of UI).
- **Live Azure outage / credit cliff:** Switch to pre-recorded full rehearsal video + committed `[E-xx]` evidence bundle.
- **Restore running close to 30 min (caught at D4):** M2 shrinks decoy dataset before D6 dry run.
