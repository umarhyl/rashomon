# Evidence Register (P-7)

Owner (register & assembly): **M5 (`@queenta-wijaya`)**
Rule: Each member commits and registers their **own** `[E-xx]` evidence at commit time — never retro-fitted on D6. M5 assembles and verifies completeness.

## Numbering note (pre-rebase tag mapping)

The branch history was force-rewritten once (rebase onto main, 2026-12-16).
M5's pre-rewrite commits carried `[E-01]` (policy freeze) and `[E-02]`
(policy_sync) per the earlier deployed numbering (orphaned revision
`f033d50`, referenced by `docs/m3-integration.md` as the 15 Dec deployment).
Under the merged-main numbering those IDs belong to M1's transit evidence
(E-01/E-02 below), and M5's freeze artifacts are **E-19** (canonical).
The rewritten commits `1588e11`/`efb2ffd` retain the old tags in their
messages; history is preserved (correct-forward, no further rewrites).
Anywhere a document cites `[E-01]`/`[E-02]` for the policy freeze or
policy_sync, read **E-19**.

## Evidence Log

| ID | Timestamp (UTC) | Artifact | Policy ref | Act/Card | Commit hash |
|----|-----------------|----------|-----------|----------|-------------|
| E-01 | 2026-12-13T04:05Z | G1 transit proof: app-01→db-01:5432 Connection REFUSED (round-trip through fw-01: UDR→NSG-transit→nft-allow→db RST) AND app-01→db-01:22 timeout (nft policy drop). Run-command transcripts in team log. | P-1 | Act 0 | (this commit) |
| E-02 | 2026-12-13T04:20Z | T-P1-udr-transit GREEN: UDR attached on snet-app/snet-db/snet-backup, fw-01 NIC IP forwarding enabled (test output in repo) | P-1 | Act 0 | (this commit) |
| E-03 | 2026-12-13T13:40Z | Cross-subscription transit proof (peering Connected): mgmt-01(10.12.90.5)→app-01:22 OPEN via fw-01; app-01→bkup-01:22 DROPPED + fw deny counter=4 packets logged (S4 path, cross-sub); bkup-01→app/db:22 OPEN (crown-jewel allow); bkup-01→app:873 timeout (873 purged everywhere) | P-1 | Act 0/S4 | (this commit) |
| E-04 | 2026-12-13T14:45Z | WORM scratch validation (scratch + scratch2 on strrbhub): version-level immutability retains ALL versions through overwrite (201 = new version, old retained) AND marker-delete (202 removes current pointer only); 2 versions survived every attack; policy-set requires control-plane immutabilityPolicies/write (data-plane role correctly lacks it) | P-2 | S2 rehearsal | (this commit) |
| E-05 | 2026-12-13T14:50Z | Production container worm-backups live: version-level WORM enabled + 30-day immutability (Unlocked until witnessed lock ceremony), 2 versions of test blob surviving overwrite attack; storage firewall default-deny (bypass None, shared-key disabled), only peer snet-mgmt via cross-sub VNet rule; mgmt-01 managed identity (20df950a) has Storage Blob Data Contributor scoped to the account | P-2, P-3 | Act 0/S2 | (this commit) |
| E-06 | 2026-12-16T07:49Z | 🔒 WORM 30-day container lock CEREMONY: `worm-backups` flipped Unlocked→Locked via `az storage container immutability-policy lock` (etag 8df592853d01561→8df5b493fc093e4), **witnessed by M3 (@umarhyl, project manager)** viewing M1's monitor directly (original plan designated M5 as witness; M3 witnessed — recorded truthfully). Teeth proven: policy-shorten rejected (ContainerImmutabilityPolicyFailure); identity delete of db-01/config DENIED 409 BlobImmutableDueToPolicy (RequestId 07a07fee); post-lock worm-copy run SUCCEEDED. Immutable until 2027-01-15. Recorded on m2-pipeline as E-15 (commit 1531dec) — reconciled here; E-15 below remains reserved for the S3 restore drill. | P-2 | Act 2 / S2 | m2-pipeline 1531dec |
| E-07 | 2026-12-16T16:00Z | `T-P2-worm` post-lock pass from bkup-01 via worm-copy MSI (D-18, RBAC fully permits — denials are pure immutability): upload new blob OK (rc=0, version 16:00:17Z, MD5 i4zh…); overwrite creates NEW version (16:00:22Z) with ORIGINAL generation retained undeletable (version-level WORM, corrects this row's pre-run wording); delete DENIED 409 "blob is immutable due to a policy" (RequestId ae3736cb-501e-0008-7076-8ddb70000000). Probe blob retained until 2027-01-15. Full log: `evidence/E-07-worm-postlock.md` | P-2 | Act 2 / S2 | (this commit) |
| E-08 | 2026-12-15T07:01Z | Act-0 SHA-256 baseline manifest generated on `bkup-01` at `/var/lib/rrb/baselines/app-01.sha256` (28,890 bytes, 321 decoy files); committed manifests `evidence/act0-baseline/pubfiles.sha256` and `evidence/act0-baseline/dbdumps.sha256` (commit b58cb23, 321 files and 3 dumps) | P-6 | Act 0, Act 4 / S3 | (this commit) |
| E-09 | 2026-12-16T07:01Z | `restic snapshots` shows 27+ generations on `prod-01` & `db-01`; `worm-copy.service` + `worm-copy.timer` active via Managed Identity (D-18): `restic check` passed and uploaded 80 blobs + `_meta/logs/*.json` to `strrbhub/worm-backups`. **AMENDED 2026-12-17 (E-20)**: generations before Dec-16 06:01 were verified full-content; the "clean" claim does NOT hold for the Dec-16 07:00–Dec-17 07:00 window (empty-tree snapshots from the stale-bind failure — see E-20). Pre-attack data was never at risk. | P-2, P-5c | Act 0, Act 1, Act 4 | (this commit) |
| E-10 | _PENDING_ | Redacted verification of MFA enforcement for administrative access, including SSH and the dashboard access path; verify that alternate paths cannot bypass MFA | P-4 | G2 | _PENDING_ |
| E-20 | 2026-12-17T07:09Z | 🩹 **Silent backup-failure incident (RESOLVED, ops)**: discovered during the post-rebuild validation drill — stale bind mount on app-01 (since Dec-16 06:41, post-attack cleanup debris) made every pull/backup/WORM copy from Dec-16 07:00 to Dec-17 07:00 capture an **empty tree**; invisible to all controls (freshness ≠ content). Pre-attack data never at risk (pre-attack snapshots + WORM intact; E-15/E-17 proofs remain valid). Recovered same day: bind remounted, watched tree restored from `fa4b784e` (baseline `OK: manifest matches`), fresh backup `3dcb6f78` full-content (333 entries), WORM copy verified. Follow-ups: backup-content alarm (issue #4, M3/M5), reset-procedure bind re-verification. Full log: `evidence/E-20-silent-backup-failure.md` | P-6, P-7 | Ops incident / post-rebuild validation | (this commit) |
| E-11 | 2026-12-16T06:37Z | Live S1 mass-change detection: `tools/cryptlock_lite.py --max-files 250` (`06:37:08Z`, 12/12 scope & 3/3 kill-switch checks green) -> `mass-change` `alert/1` in `/var/lib/rrb-m3/alerts.jsonl` at `06:37:21.25Z` (13.1 s latency <=120 s, verbatim P-5a text, `policy_sync --check` 0 drift, `/etc/hosts` unchanged) | P-5a, P-5b | Act 1 / S1 | (this commit) |
| E-12 | 2026-12-16T07:02Z | Live alert-driven two-host abort & between-batches proof: `/srv/agent/ABORT` created on `app-01` & `bkup-01`, `restic-backup.service` `LoadState=masked` & `ActiveState=inactive`, wrapper pre-flight exit `3`, live between-batches abort (`07:02:22Z`, `phase=between_batches`, `rc=3`, `db-01` unchanged at 27 snapshots), zero service-account `NOPASSWD` sudoers | P-5c | Act 1 / S1 | (this commit) |
| E-13 | 2026-12-16T05:51Z | Log Analytics `poller-azactivity.timer` active: captured `storage-blob` `DeleteBlob` 403 denial (`b383785b-601e-0013-3d1c-8de573000000`) in `/var/lib/rrb-m3/azure.jsonl` and converted to `blob-delete-attempt` `alert/1` (genuine WORM 409 lock denial recorded separately in E-06; Azure end-to-end latency pending) | P-2, P-5a | Act 2 / S2 | (this commit) |
| E-14 | 2026-12-16T06:35Z | Live S4 firewall drop: `app-01` -> `bkup-01:22` blocked at `06:35:13Z` -> `deny/1` in `/var/lib/rrb-m3/fw.jsonl` at `06:35:44Z` (31 s) -> verbatim P-5a `fw-drop` `alert/1` in `alerts.jsonl` at `06:35:51.65Z` (38.7 s end-to-end <=120 s) | P-1, P-5a | Act 3 / S4 | (this commit) |
| E-15 | 2026-12-16T12:39:51Z | Warm-VM S3 drill on `restore-01`: reconstructed 45 WORM blobs at cutoff 12:05Z, `restic check` passed, restored snapshot `c14422b81048`, and verified 321/321 baseline checksums. `evidence/m4-restore-20261216.jsonl` records 4 s from script start to report; cold-boot time is excluded. | P-6 | Act 4 / S3 | cbc6e004b87b54239d55306f7ec359fa093d7609 |
| E-16 | _PENDING_ | Dashboard 4-panel screenshot (snapshots, sparkline, MATCH ✓ alert feed, DENIED/restore) | P-5b, P-7 | Act 0–5 | _PENDING_ |
| E-17 | 2026-12-17T05:38:42Z | 🔨 **bkup-01 death & rebuild drill (D4)**: VM+disk deleted 04:24:28Z, rebuilt from locked WORM only — 98 pinned immutable blob versions (D-16), escrowed passwords, both baselines; `restic check` PASS both repos; snapshots restored (prod-01 `c14422b8…`, db-01 `b2c32544…`); **100% exact baseline match both trees; RTO 10m35s ≤ 30min (P-6)**. Drill exposed 3 real bugs (sshfs daemonized-under-systemd, third apt-mirror assumption, identity-role gap chain) — all fixed w/ TDD (suite 168/168). Post-drill stack healthy. `stop-all.sh` deallocation proof (row's D5 half) still pending. Full log: `evidence/E-17-bkup-rebuild-drill.md` | P-6, P-7 | Ops / D4–D5 | (this commit) |
| E-18 | _PENDING_ | Final dry-run timing log + `demo-freeze` tag verification | P-7 | G6 | _PENDING_ |
| E-19 | 2026-12-14 (frozen) / 2026-12-16 (this commit) | Frozen `policies/policy.md` (P-1..P-7, STATUS: FROZEN) + `policies/alert_policy.txt` (7 entries, all bodies verbatim from policy.md — byte-identical to M3's live-deployed revision f033d50) + golden fixtures for ALL 7 alert types (`tests/fixtures/alerts/`, policy_text generated via `lib/policy_render.py`) + `tools/policy_sync.py --check` (0 drift, 7 clauses, 14 records) + coverage guard test. Authored by M5 (commits 1588e11/efb2ffd carry pre-rewrite tags [E-01]/[E-02] — see Numbering note; this row is canonical). | P-5b, P-7 | Act 0 / G0–G1 | (this commit) |

## Traceability Matrix (P-1..P-7)

Fill rows P-1..P-3 on D2, P-4..P-6 on D3, and finalize P-1..P-7 on D4 (included in Report body).

| Policy | Control | Test | Alert | Evidence |
|--------|---------|------|-------|----------|
| **P-1** — Backup isolation & credential asymmetry | Pull-only sshfs over port 22; `fw-01` UDR + nftables zone drop; zero prod-initiated flows | `T-P1-udr-transit`, `T-P1-pull-only`, `T-P1-fw-drop` | `P-5a` `fw-drop` | E-01, E-02, E-03, E-14 |
| **P-2** — Immutability & retention | Azure Blob WORM container (`worm-backups`, 30-day locked retention); append-only restic | `T-P2-worm`, `test_snapshots_schema.py` | `P-5a` `blob-delete-attempt` | E-04, E-05, E-06, E-07, E-09, E-13 |
| **P-3** — Least-privilege backup identity | Scoped backup identity / storage firewall default-deny; chrooted `internal-sftp` read-only pull user, key on `bkup-01` only | `T-P3-leastpriv`, `tools/sas_check.sh` | `P-5a` `credential-abuse` (fixture only, emitter pending) | E-05, E-14 |
| **P-4** — Privileged access hardening | MFA required for all administrative console logins (JIT limitation documented for Azure for Students); SSH and dashboard access paths require verification | Test MFA enforcement and check for bypass paths; record redacted evidence | N/A (preventive) | _PENDING (E-10)_ |
| **P-5a** — Detection thresholds | `mgmt-01` evaluator full-listing diff ≤30 s (>200 files/10 min); fw & Activity Log pollers | `test_m3_pull.py`, `test_poller_azactivity.py`, `test_deny_alerts.py` | `mass-change`, `blob-delete-attempt`, `fw-drop`, `credential-abuse` (fixture only, emitter pending) | E-11, E-13, E-14 |
| **P-5b** — Alert delivery & verbatim policy | Single-source `lib/policy_render.py` + `policies/alert_policy.txt`; dashboard MATCH ✓; ≤120 s delivery | `test_policy_render.py`, `tools/policy_sync.py --check` | All `alert/1` records | E-11 _(pending: E-16)_ |
| **P-5c** — Fail-safe abort & quarantine | ABORT flag pre-flight/between-batches + `systemctl stop/mask`; ≥2 clean generations retained | `test_abort_gate.py`, `test_snapshots_schema.py` | `sensor-offline`, `sensor-suppressed` | E-09, E-12 |
| **P-6** — Recovery assurance | Isolated restore VM in `snet-mgmt` from locked copy; `restore/1` RTO stream + SHA-256 baseline check | `test_restore_events.py`, S3 timed drill | N/A (restore stream) | E-08, E-15 _(pending cold-boot timing; E-17 pending)_ |
| **P-7** — Audit & evidence | Committed JSONL/log artifacts registered in `E-REGISTER.md` with unique IDs and commit hashes | `test_alert_record_schema.py`, G0–G6 gate audits | All alerts + `deny/1` | E-01..E-19 |

## Rules

- Every claim sentence in report sections 4–8 carries an `[E-xx]` tag.
- Commit format: `type(scope): what [P-x] [E-yy]` (e.g. `test(blob): T-P2 delete-denial green [P-2] [E-07]`).
- Each member tags and commits their **own** evidence; M5 only assembles and verifies.
- Evidence = committed artifact + commit hash in this register.
