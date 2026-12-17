# PRD — Rashomon

**Product:** Ransomware-Ready Backup (RRB)
**Version:** 1.0-draft · **Status:** for team sign-off (D0)
**Owner:** Rashomon team (6) · **Doc owner:** M5

---

## 1. Summary

Rashomon is a backup and recovery product that assumes ransomware will
succeed against production — and makes that success irrelevant. It pulls
backups from production into an isolated zone, locks one copy so that no
identity (including the backup system's own) can delete it, detects
mass-modification events in near real time from infrastructure the attacker
cannot reach, and restores to a clean host on a timer.

**One-line value proposition:** *A clean copy survives, and the restore is
timed.*

## 2. Problem

Ransomware attacks production first and backups second. Standard backup
setups fail four ways, each of which Rashomon treats as a first-class
requirement:

1. **Backups are reachable from production.** Push-based agents hold
   credentials that reach the backup server, so the malware that encrypted
   the app also deletes or encrypts the backups.
2. **"Immutable" copies aren't.** A locked directory on the backup server
   is only as immutable as the root account that owns it.
3. **Detection is on the attacker's turf.** Host-based sensors on
   compromised machines can be killed, and mass-encryption goes unnoticed
   until someone opens a file.
4. **Nobody has actually restored.** Untested restores fail — wrong
   versions, missing dependencies, no idea how long recovery takes.

## 3. Users and personas

| Persona | Description | Primary need |
|---|---|---|
| **Priya, the ops admin** | Runs the app servers; on-call when the alert fires | Trustworthy alerts with few false positives; clear next action per alert |
| **Sam, the backup operator** | Owns the backup zone and the recovery console | Scheduled pulls that just work; restore drills that are boring |
| **Dana, the security lead** | Accountable for the incident response | Evidence chain: what happened, what was denied, what was recovered, how fast |
| **The auditor** | Reviews control effectiveness after the fact | Every control traceable to a written policy line with committed proof |
| **The attacker** (anti-persona) | Holds root on a production host | Rashomon must deny value: no backup credentials to steal, no delete path to the locked copy, no way to silence detection |

The attacker-as-persona drives the core design: every trust decision assumes
production is already compromised.

## 4. Goals and non-goals

### Goals

1. Backups that production cannot delete, encrypt, or silence — enforced by
   architecture (credential asymmetry + WORM), not by configuration hygiene.
2. Mass-change detection that survives attacker suppression.
3. A restore drill that is **timed and verified** — recovery as a measured
   number, not an aspiration.
4. Every alert traceable to a numbered policy clause; every control to
   committed evidence.
5. Total cost that fits a student budget and an ops pattern that fits a
   6-day build calendar (see §8).

### Non-goals (explicitly out of scope)

- General-purpose SIEM, flow analysis, or threat-intel enrichment.
- Low-and-slow ransomware (< threshold rate). Accepted scope limit, stated
   publicly.
- Continuous backup / CDP. RPO is 24 h by policy.
- Push-based backups, Windows agents, multi-tenant operation.
- Detecting attacks on the backup zone itself beyond fail-safe aborts.

## 5. Scenarios (drives everything)

These four product scenarios are the acceptance surface — each maps to one
attack card and one demo act:

### S1 — Ransomware hits the app server
The attacker gains app-user access to production and mass-encrypts the
user-file tree. **Rashomon must:** detect the mass change from the mgmt
zone (not the compromised host) within 120 s; abort the in-flight backup
job so encrypted files never become the "latest" generation; alert with
the exact policy clause text; retain ≥2 clean generations.
**Outcome for the user:** an alert, not a catastrophe.

### S2 — The backups themselves are attacked
Using stolen backup-identity credentials, the attacker attempts to delete
the locked copy. **Rashomon must:** deny the deletion at the storage layer
(before retention expiry), log the attempt, and alert on the attempt
itself — even though it was denied.
**Outcome:** the attack is visible and futile.

### S3 — The restore drill
The operator restores from the copy that survived S2 to a clean, isolated
host. **Rashomon must:** complete within the 30-minute RTO, verify every
file against the pre-incident baseline (checksums), and record the
timeline as authoritative evidence.
**Outcome:** "restored in 27 minutes, 100% verified" — a number the team
can say out loud.

### S4 — The backup account is abused
The attacker attempts to use backup credentials from outside the backup
zone — SSH from prod toward bkup, blob operations from unauthorized
locations. **Rashomon must:** drop the network path (firewall, logged),
deny the storage operations (identity scope), and alert on the anomalous
use.
**Outcome:** stolen credentials that open nothing.

## 6. Functional requirements

Requirements use the product's internal IDs; policy mappings cite
`policies/policy.md` (frozen).

### 6.1 Backup pipeline
| ID | Requirement | Policy |
|---|---|---|
| F-01 | Backup jobs SHALL pull from production over read-only mounts (sshfs, port 22 only); production exposes no backup agent, no shell, no listening service beyond sshd | P-1, P-3 |
| F-02 | The pull account SHALL be chrooted, key-restricted, non-interactive; its key exists only on the backup server | P-3 |
| F-03 | A scheduled job SHALL snapshot watched trees at policy cadence, maintaining ≥2 generations with no prune during the protection window | P-2, P-5c |
| F-04 | A copy job SHALL replicate snapshots into WORM storage (container-level 30-day locked retention) using a create-only credential | P-2 |

### 6.2 Detection & response
| ID | Requirement | Policy |
|---|---|---|
| F-05 | The mgmt-zone evaluator SHALL pull full-listing diffs of watched trees every ≤30 s; it is the sole detection verdict authority | P-5a |
| F-06 | An alert SHALL fire within 120 s of the 200-files/10-min threshold, the blob-deletion attempt, the prod→backup dropped connection, or out-of-zone credential use | P-5a |
| F-07 | Every alert SHALL carry its policy ID in the title and the clause text verbatim in the body (rendered from the policy source — never hand-written) | P-5b |
| F-08 | On threshold trip or sensor loss, the affected backup job SHALL abort and quarantine before encrypted data becomes the latest generation | P-5c |
| F-09 | Denial events (firewall drops, storage denials) SHALL be polled and recorded as first-class evidence rows, independent of any UI | P-7 |

### 6.3 Recovery
| ID | Requirement | Policy |
|---|---|---|
| F-10 | Restore SHALL target a clean, isolated host in the mgmt zone, using a freshly minted read-only credential scoped to the locked copy | P-1, P-6 |
| F-11 | The restore pipeline SHALL emit a timestamped event stream (phases + per-file progress) that constitutes the authoritative RTO record | P-6 |
| F-12 | Verification SHALL compare every restored file against the pre-incident baseline (anchored off-machine) and report exact match counts | P-6 |

### 6.4 Console

**Dashboard stack (M4, [issue #5](https://github.com/umarhyl/rashomon/issues/5)).**
Grafana replaces the React dashboard (D-20). Flask remains a read-only JSON
API through Gunicorn over TLS on `mgmt-01:8443`; Grafana accesses it through
the Infinity data source and refreshes panels every five seconds. MFA for the
Grafana access path remains pending and must be verified before claiming P-4.

Flask reads schema-validated records from `/var/lib/rrb/` and uses
`lib/policy_render.py` to supply the verbatim policy clause. Grafana's
data-source query compares it with the recorded alert text for `MATCH`.
This server-side comparison deviates from the original plan's browser-side
comparison; record the deviation in the report. Only `dash/puller.py`
retrieves data from other hosts. Backup credentials never enter the browser.

| ID | Requirement | Policy |
|---|---|---|
| F-13 | The console SHALL display: snapshot generations + freshness, live change-rate vs threshold, the alert feed, denied-action log, and restore progress | P-5b, P-7 |
| F-14 | The console SHALL display each alert with its policy clause side-by-side, with a match indicator computed by string comparison in the Grafana query (D-20; differs from original browser-side requirement) | P-5b |
| F-15 | Console access SHALL require MFA | P-4 |

## 7. Non-functional requirements

| ID | Requirement |
|---|---|
| N-01 | **Security invariants**: zero production-initiated network flows; zero listening ports on production beyond sshd; no sudoers passwordless rules anywhere |
| N-02 | **Availability of evidence**: all events land as JSONL records with schemas under `schemas/` — machine-consumable by the console, report, and auditor alike |
| N-03 | **Clock discipline**: one clock authority (mgmt, NTP-synced); restore timestamps are the RTO source of truth |
| N-04 | **Cost**: runs within a student cloud subscription (~USD 15/member with on-demand deallocation; see master plan) |
| N-05 | **Blast radius**: compromise of any single production host grants the attacker no path to read, delete, or encrypt any backup generation |
| N-06 | **Rebuildability**: the backup server is reconstructable from repo code + escrowed credentials + the locked copy (drilled and timed) |
| N-07 | **Explainability**: every component small enough that any team member can explain any part of the system on demand (per-person grading) |

## 8. Acceptance criteria

The product ships when, on demo day:

1. All four scenarios S1–S4 pass live, in one chronological storyline.
2. `policy_sync --check` reports 0 drift between alert text and policy.
3. The timed restore completes ≤30 min with 100% checksum match, on camera,
   from the copy that survived a demonstrated deletion attempt.
4. No single identity in the system can both write and delete backup data
   (verified by scripted SAS-scope checks).
5. Every alert observed during the demo maps 1:1 to a numbered policy
   clause, verifiable at a glance in the console.
6. The runtime manifest is complete and matches the deployed state.
7. The evidence register contains ≥1 artifact per control, each with a
   commit hash.

## 9. Success metrics

| Metric | Target | Measured by |
|---|---|---|
| Detection latency (threshold → alert visible) | ≤120 s | console latency stamp (mgmt clock) |
| Restore time objective | ≤30 min (stretch 15) | restore event stream |
| Checksum match on restore | 100% | verification phase output |
| Policy drift | 0 | `policy_sync --check` |
| Alert-to-policy coverage | every clause ≥1 firing alert | console per-clause counters |
| Attacker capability after prod compromise | 0 backup deletions possible | S2/S4 denial logs |

## 10. Risks & constraints

- **Time**: 6 working days from policy freeze to demo (master plan D0–D6,
  gates G0–G6). Cut ladder pre-agreed in software-layer plan §6; the
  never-cut list protects the graded core.
- **Budget**: cloud credit is finite and expires to zero (all VMs stop).
  Deallocation discipline is a product requirement, not a nicety.
- **WORM irreversibility**: retention locks cannot be undone; validation on
  scratch containers is mandatory before the real lock.
- **Scope limit (public)**: low-and-slow ransomware below threshold is not
  detected; RPO is 24 h. Stated in the report as accepted trade-offs.

## 11. Open questions

| # | Question | Owner | Due |
|---|---|---|---|
| Q-1 | What is the production workload (app + DB) to be protected? | Team | D0 |
| Q-2 | restic version pin (apt vs static) | M2 | D0 |
| Q-3 | Sensor inotify mechanism (subprocess vs ctypes) — only if sensor is built | M3 | D0 |

---

*Sources include the master plan (`Ransomware-Ready-Backup-Plan.docx`), the
software-layer plan (`RRB-Software-Layer-Plan.docx`) and `docs/DECISIONS.md`.
These documents govern conflicts except for the React frontend change in §6.4.*
