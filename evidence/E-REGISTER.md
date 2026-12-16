# Evidence register (P-7)

Format: one row per artifact. Fill at commit time — never retro-fitted on D6.

| ID | Timestamp (UTC) | Artifact | Policy ref | Act/Card | Commit hash |
|----|-----------------|----------|-----------|----------|-------------|
| E-01 | 2026-12-13T04:05Z | G1 transit proof: app-01→db-01:5432 Connection REFUSED (round-trip through fw-01: UDR→NSG-transit→nft-allow→db RST) AND app-01→db-01:22 timeout (nft policy drop). Run-command transcripts in team log. | P-1 | Act 0 | (this commit) |
| E-02 | 2026-12-13T04:20Z | T-P1-udr-transit GREEN: UDR attached on snet-app/snet-db/snet-backup, fw-01 NIC IP forwarding enabled (test output in repo) | P-1 | Act 0 | (this commit) |
| E-03 | 2026-12-13T13:40Z | Cross-subscription transit proof (peering Connected): mgmt-01(10.12.90.5)→app-01:22 OPEN via fw-01; app-01→bkup-01:22 DROPPED + fw deny counter=4 packets logged (S4 path, cross-sub); bkup-01→app/db:22 OPEN (crown-jewel allow); bkup-01→app:873 timeout (873 purged everywhere) | P-1 | Act 0/S4 | (this commit) |
| E-04 | 2026-12-13T14:45Z | WORM scratch validation (scratch + scratch2 on strrbhub): version-level immutability retains ALL versions through overwrite (201 = new version, old retained) AND marker-delete (202 removes current pointer only); 2 versions survived every attack; policy-set requires control-plane immutabilityPolicies/write (data-plane role correctly lacks it) | P-2 | S2 rehearsal | (this commit) |
| E-05 | 2026-12-13T14:50Z | Production container worm-backups live: version-level WORM enabled + 30-day immutability (Unlocked until witnessed lock ceremony), 2 versions of test blob surviving overwrite attack; storage firewall default-deny (bypass None, shared-key disabled), only peer snet-mgmt via cross-sub VNet rule; mgmt-01 managed identity (20df950a) has Storage Blob Data Contributor scoped to the account | P-2, P-3 | Act 0/S2 | (this commit) |
| E-08 | 2026-12-15T07:01Z | Act-0 SHA-256 baseline manifest generated on `bkup-01` at `/var/lib/rrb/baselines/app-01.sha256` (28,890 bytes, 321 decoy files) | P-6 | Act 0, Act 4 / S3 | (this commit) |
| E-09 | 2026-12-16T07:01Z | `restic snapshots` shows 27+ clean generations on `prod-01` & `db-01`; `worm-copy.service` + `worm-copy.timer` active via Managed Identity (D-18): `restic check` passed and uploaded 80 blobs + `_meta/logs/*.json` to `strrbhub/worm-backups` | P-2, P-5c | Act 0, Act 1, Act 4 | (this commit) |
| E-11 | 2026-12-16T06:37Z | Live S1 mass-change detection: `tools/cryptlock_lite.py --max-files 250` (`06:37:08Z`, 12/12 scope & 3/3 kill-switch checks green) -> `mass-change` `alert/1` in `/var/lib/rrb-m3/alerts.jsonl` at `06:37:21.25Z` (13.1 s latency <=120 s, verbatim P-5a text, `policy_sync --check` 0 drift, `/etc/hosts` unchanged) | P-5a, P-5b | Act 1 / S1 | (this commit) |
| E-12 | 2026-12-16T07:02Z | Live alert-driven two-host abort & between-batches proof: `/srv/agent/ABORT` created on `app-01` & `bkup-01`, `restic-backup.service` `LoadState=masked` & `ActiveState=inactive`, wrapper pre-flight exit `3`, live between-batches abort (`07:02:22Z`, `phase=between_batches`, `rc=3`, `db-01` unchanged at 27 snapshots), zero service-account `NOPASSWD` sudoers | P-5c | Act 1 / S1 | (this commit) |
| E-13 | 2026-12-16T05:51Z | Log Analytics `poller-azactivity.timer` active: captured `storage-blob` `DeleteBlob` 403 denial (`b383785b-601e-0013-3d1c-8de573000000`) in `/var/lib/rrb-m3/azure.jsonl` and converted to `blob-delete-attempt` `alert/1` (genuine WORM 409 lock denial & Azure ingestion latency pending lock ceremony) | P-2, P-5a | Act 2 / S2 | (this commit) |
| E-14 | 2026-12-16T06:35Z | Live S4 firewall drop: `app-01` -> `bkup-01:22` blocked at `06:35:13Z` -> `deny/1` in `/var/lib/rrb-m3/fw.jsonl` at `06:35:44Z` (31 s) -> verbatim P-5a `fw-drop` `alert/1` in `alerts.jsonl` at `06:35:51.65Z` (38.7 s end-to-end <=120 s) | P-1, P-5a | Act 3 / S4 | (this commit) |

## Rules

- Every claim sentence in report sections 4–8 carries an [E-xx] tag.
- Each member tags their OWN evidence; M5 only assembles.
- Evidence = committed artifact + commit hash in this register.
