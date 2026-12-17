# Rashomon (ラショウモン) — Ransomware-Ready Backup

**Course:** Network Security (ET234302) — Final Project (Idea 8)
**Institution:** Institut Teknologi Sepuluh Nopember (ITS), FTEIC — Odd Semester 2026/2027
**Report Owner:** M5 (`@queenta-wijaya`) · **Status:** v0.9 (Sections 1–9 complete with live E-01..E-20 evidence; awaiting D6 final dry-run timings, E-16 dashboard screenshot, and final commit hashes)

---

## 1. Executive Summary & Architecture

### 1.1 Executive Summary

Modern ransomware targets production workloads first and backup infrastructure second. Conventional backup deployments routinely fail under compromise for four structural reasons: (1) production hosts hold push-based backup credentials that attackers reuse to erase or encrypt backups; (2) "immutable" directories stored on a backup server remain deletable by root on that server; (3) host-based detection agents run on compromised machines where attackers can silence them; and (4) recovery procedures are rarely timed or verified end-to-end.

**Rashomon** (*Ransomware-Ready Backup*, RRB) is a zoned backup and recovery architecture deployed on Microsoft Azure that assumes production will be compromised and renders that compromise survivable. Its core guarantee is summarized in one sentence:

> **A clean copy survives, and the restore is timed.**

Specifically, Rashomon enforces four defense-in-depth invariants:

1. **Pull-only isolation & credential asymmetry (`P-1`, `P-3`):** Production hosts (`app-01`, `db-01`) run no backup agent, hold no backup credentials, and initiate zero flows toward the backup zone. `bkup-01` pulls watched trees over a read-only `sshfs` mount on TCP port 22 using a restricted, chrooted `internal-sftp` account whose private key exists only on `bkup-01`. Port 873 (`rsync`) is purged from the stack `[E-03]`.
2. **Control-plane immutability (`P-2`):** Local append-only `restic` snapshots (with `forget`/`prune` disabled during the protection window; 27+ generations observed `[E-09]`, but some app snapshots had empty trees `[E-20]`) are replicated into an **Azure Blob Storage WORM** container (`strrbhub/worm-backups`) with a **30-day version-level time-based retention policy** (`D-16`), permanently **locked** via ARM on 2026-12-16 (`E-06`, immutable until 2027-01-15). The WORM copy uses managed identity rather than create-only SAS (`D-18`); the P-2 and P-3 deviations are documented in §8.
3. **Out-of-band detection & fail-safe abort (`P-5a`, `P-5b`, `P-5c`):** The management evaluator (`mgmt-01`) polls production listings every ≤30 s and triggers two-host abort and quarantine on mass change or listing loss (measured **13.1 s** for S1 `[E-11]` `[E-12]`, verbatim `P-5a` text with 0 drift). Firewall drops (**38.7 s** end-to-end `[E-14]`) and storage deletion attempts (`[E-13]`) produce alert-only records. Credential-abuse alert emission and the 120-second Azure alert delivery target remain to be verified end-to-end.
4. **Timed, checksum-verified recovery (`P-6`, `P-7`):** Recovery selects immutable version IDs (`D-16`) and targets a ≤30-minute RTO and 24-hour RPO. A warm-VM restore matched 321/321 baseline checksums (`E-15`); the successful rebuild playbook matched both baselines in 10m35s (`E-17`). These timings exclude cold boot or earlier provisioning and failed attempts respectively, so neither establishes recovery time from initial VM loss.

### 1.2 Architecture & Zones Diagram

The topology spans **two Azure for Students subscriptions joined by cross-tenant VNet peering** — a deliberate design decision (`D-11`, `D-14`) driven by the 6-vCPU-per-region student quota. The **hub VNet** (`10.11.0.0/16`, M1's subscription `e47e2951`) hosts the firewall, production zones, and WORM storage account `strrbhub` (`D-15`); the **peer VNet** (`10.12.0.0/16`, a teammate's subscription `39677d40`) hosts the backup and management zones. Bidirectional peering with forwarded traffic, plus **symmetric UDRs on both sides**, forces every inter-zone flow — including intra-peer traffic — through `fw-01` (`10.11.99.5`) with IP forwarding enabled, using the standard hub-spoke NVA pattern (`D-12`) `[E-01]` `[E-02]` `[E-03]`. Because Azure B-series VMs (`Standard_B2ats_v2`) impose a single-NIC cap, `fw-01` enforces zone boundaries using **nftables named sets (`ip saddr` / `ip daddr`)** rather than multi-interface `iifname`/`oifname` pairs.

```mermaid
flowchart LR
    subgraph HUB["Hub VNet 10.11.0.0/16 (M1 subscription)"]
        subgraph Prod["Production Zone (snet-app and snet-db)"]
            APP["app-01 (10.11.10.5)<br/>Watched tree: /srv/pubfiles<br/>sshd :22 (chroot internal-sftp + rrb-listing)"]
            DB["db-01 (10.11.20.5)<br/>DB dump tree<br/>sshd :22 (chroot internal-sftp)"]
        end

        subgraph FW["Firewall Zone (snet-fw)"]
            FW01["fw-01 (10.11.99.5)<br/>nftables named sets (saddr/daddr)<br/>UDR transit + logged DROP"]
        end
    end

    subgraph PEER["Peer VNet 10.12.0.0/16 (teammate subscription, cross-tenant peering)"]
        subgraph Bkup["snet-backup (Backup Zone)"]
            BKUP["bkup-01 (10.12.30.5)<br/>sshfs RO mount + restic 0.16.4 (append-only)<br/>WORM copy via managed identity (D-18)<br/>ABORT flag + systemctl mask gate"]
        end

        subgraph Mgmt["snet-mgmt (Management & Restore Zone)"]
            MGMT["mgmt-01 (10.12.90.5)<br/>Evaluator (≤30s diff, sole verdict)<br/>fw-journald + Log Analytics pollers<br/>Grafana :3000 + local API :8443<br/>Ansible control node"]
            RESTORE["restore-01 (10.12.90.10, per-drill)<br/>Clean isolated restore target<br/>Deallocated between drills"]
        end
    end

    WORM[("Azure Blob Storage<br/>strrbhub / worm-backups<br/>30-day LOCKED version-level WORM (E-06)")]

    HUB <-. "VNet peering (Connected,<br/>forwarded-traffic, all flows via fw-01)" .-> PEER

    BKUP -- "Pull-only SSH/SFTP :22 (NEW)" --> FW01
    FW01 -- "Allowed NEW (bkup -> prod :22)" --> APP
    FW01 -- "Allowed NEW (bkup -> prod :22)" --> DB
    APP -- "Allowed app -> db :5432 (D-13)" --> FW01
    APP -. "Prod -> Bkup :22 (DROPPED & LOGGED)" .-> FW01

    MGMT -- "SSH :22 (listing / fw-journal / abort)" --> FW01
    FW01 -- "Allowed NEW (mgmt -> prod/bkup)" --> BKUP

    BKUP -- "HTTPS :443 managed identity (D-18;<br/>sp=c SAS as gate-test artifact)" --> WORM
    WORM -- "HTTPS :443 restore by version ID (D-16)" --> RESTORE
    MGMT -- "Log Analytics StorageBlobLogs (:443)" --> WORM
```

### 1.3 Virtual Machine & Zone Inventory

| Host | Zone / Subnet | Address & Size | Primary Role | Inbound Allowed |
|------|---------------|----------------|--------------|-----------------|
| `fw-01` | `snet-fw` (hub) | `10.11.99.5` (`Standard_B2ats_v2`) | Inline UDR router & `nftables` zone firewall (named sets, logged default drop) | Transit via UDR (`nsg-edge`); SSH `:22` from `mgmt-01` |
| `app-01` | `snet-app` (hub) | `10.11.10.5` (`Standard_B2s_v2`) | Production application host + decoy watched tree `/srv/pubfiles` (321 files) | SSH `:22` only (from `bkup-01` & `mgmt-01`) |
| `db-01` | `snet-db` (hub) | `10.11.20.5` (`Standard_B2s_v2`) | Production database host + scheduled DB dump tree | SSH `:22` (from `bkup-01`/`mgmt-01`); `:5432` from `app-01` (`D-13`) |
| `bkup-01` | `snet-backup` (peer) | `10.12.30.5` (`Standard_B2ats_v2`) | Read-only `sshfs` puller, `restic 0.16.4` repos, WORM uploader (managed identity), abort gate | SSH `:22` from `mgmt-01` only |
| `mgmt-01` | `snet-mgmt` (peer) | `10.12.90.5` (`Standard_B2als_v2`) | Sole detection evaluator, fw/Log Analytics pollers, Flask JSON API (`:8443` loopback TLS), Grafana 13.4.0 (`:3000` loopback), Ansible control node | SSH `:22` (key-only; MFA re-enablement pending); `:8443` & `:3000` loopback-only |
| `restore-01` | `snet-mgmt` (peer) | `10.12.90.10` (`Standard_B2ats_v2`) | Clean, isolated per-drill restore target for S3 timed recovery (deallocated between drills) | SSH `:22` from `mgmt-01` only |

---

## 2. Security Policy (P-1…P-7, Verbatim Frozen)

The following policy clauses are copied **verbatim** from the frozen source of truth (`policies/policy.md`, signed off at D0). Every alert emitted by Rashomon embeds its policy ID in the title and renders the corresponding clause text verbatim via `lib/policy_render.py`, continuously verified by `tools/policy_sync.py --check` (0 drift) `[E-19]` (canonical ID — see the register's numbering note for the pre-rebase `[E-01]`/`[E-02]` tags).

### P-1 — Backup isolation and credential asymmetry

Backup replication SHALL be pull-only from the dedicated backup zone: the backup server initiates every connection; the private pull key exists only on bkup-01; production systems hold no credentials that reach any backup resource; the backup zone accepts inbound connections only from mgmt-01.

### P-2 — Immutability and retention

Recovery data SHALL reside in WORM (immutable) storage under a container-level time-based retention of 30 days, locked before first upload; deletion or modification of locked recovery data SHALL be denied to every identity, including the backup service identity, before retention expiry.

### P-3 — Least-privilege backup identity

The backup service identity SHALL be non-interactive and write-only to the locked copy (create permissions only, no read or delete rights); the pull account on production SHALL be restricted to read-only access to the designated watched trees, with no shell, no port forwarding, and no access outside its chroot.

### P-4 — Privileged access hardening

Every administrative console login in the project scope SHALL require multi-factor authentication. (Just-in-time elevation is not available on Azure for Students and is recorded as a limitation.)

### P-5 — Detection and response

**P-5a (thresholds).** An alert SHALL fire when more than 200 files change within 10 minutes on any watched tree; when any deletion of locked recovery data is attempted; when any connection from production toward the backup zone is dropped; and when the backup identity is used outside the backup zone.

**P-5b (delivery).** Every alert SHALL be delivered to mgmt-01 within 120 seconds, with its policy ID in the title and the policy clause text verbatim in the body.

**P-5c (fail-safe).** On a tripped mass-change threshold the affected backup job SHALL abort and quarantine, with at least 2 clean generations retained; loss of the on-host sensor (heartbeat or poll continuity) SHALL be treated as a detection event of equal weight.

### P-6 — Recovery assurance

A restore from the locked copy to a clean, isolated restore host SHALL complete within a recovery time objective of 30 minutes, with a recovery point objective of 24 hours, evidenced by a timed drill whose timestamps and checksum verification against the anchored baseline are recorded.

### P-7 — Audit and evidence

Every control SHALL produce committed evidence (logs, alerts, test outputs) sufficient to demonstrate enforcement of P-1 through P-6; each evidence artifact SHALL be registered with a unique identifier and commit hash.

---

## 3. Controls per Zone & Policy

### 3.1 Firewall Zone (`fw-01`, `P-1`)
- **Inline UDR Transit & Named Sets:** All production (`10.11.10.0/24`, `10.11.20.0/24`), backup (`10.12.30.0/24`), and management (`10.11.90.0/24`, `10.12.90.0/24`) subnets route inter-zone traffic via UDRs through `fw-01` (`10.11.99.5`) with NIC IP forwarding, `net.ipv4.ip_forward=1`, and explicit `nsg-edge` allow-transit (`D-12`) `[E-01]` `[E-02]`.
- **Default-Drop Policy & Logged Denies:** `/etc/lab/fw/nftables.conf` enforces default `drop`, allows `ct state established,related`, allows `bkup-01 → prod:22` (pull-only), `app-01 → db-01:5432` (`D-13`), and `mgmt-01` admin SSH, while explicitly dropping and logging any `prod → bkup` traffic with prefix `fw PROD->BKUP DENY ` `[E-03]` `[E-14]`. Port 873 (`rsync`) is completely absent and verified to time out `[E-03]`.

### 3.2 Production Zone (`app-01`, `db-01`, `P-1`, `P-3`)
- **Zero Backup Footprint:** Production VMs install stock `openssh-server` only—no `restic`, no `rsync`, no backup credentials, and no outbound flows to `bkup-01`.
- **Restricted Forced-Command Accounts:** `mgmt-01` pulls file metadata via a dedicated `rrb-listing` account locked to `services/evaluator/listing-shell` (accepting only the literal request `listing`, returning NUL-delimited metadata for the 321 files in `/srv/pubfiles`, rejecting arbitrary commands like `id`), while `bkup-01` pulls via chrooted `internal-sftp` read-only mounts.
- **Anchored Baseline:** The Act-0 SHA-256 baseline manifest for `/srv/pubfiles` (321 decoy files, 28,890 bytes) is generated and stored off-prod on `bkup-01` at `/var/lib/rrb/baselines/app-01.sha256` `[E-08]`.

### 3.3 Backup Zone (`bkup-01` & `strrbhub/worm-backups`, `P-2`, `P-3`, `P-5c`)
- **Read-Only Pull & Append-Only Restic:** `bkup-01` mounts `/mnt/pull/app-01` and `/mnt/pull/db-01` read-only via `sshfs` with fail-closed `mountpoint -q` checks, and backs up into `/srv/restic/prod-01` and `/srv/restic/db-01` using pinned `restic 0.16.4` (`apt-mark hold restic`). `forget`/`prune` are disabled during the demo window. E-20 records an interval with empty app snapshots, so generation count alone does not establish clean content. Repo passwords live in `/etc/restic/*.pwd` (`root 0400`) with printed off-repo escrow.
- **Locked Version-Level WORM Storage (`D-16`) & Managed Identity (`D-18`):** `worm-copy.service` + `worm-copy.timer` run `restic check` first and replicate blobs + `_meta/logs/*.json` to `strrbhub/worm-backups` via `bkup-01`'s Managed Identity (`Storage Blob Data Contributor`). Storage shared-key access is disabled and the storage firewall is default-deny (allowing only peer `snet-mgmt` and `snet-backup` via cross-sub VNet rules) `[E-05]` `[E-09]`. Scratch validation confirmed version-level immutability preserves prior versions across both overwrite (`HTTP 201`) and marker-delete (`HTTP 202`) `[E-04]`, and the production container was permanently locked via ARM on 2026-12-16 (immutable until 2027-01-15), with live delete attempts failing `HTTP 409 BlobImmutableDueToPolicy` `[E-06]`.
- **Two-Host Fail-Safe Abort (`P-5c`):** Both `restic-backup.service` and `worm-copy.service` check `/srv/agent/ABORT` pre-flight and between batches (exit code `3`). Upon alert, `mgmt-01` invokes restricted forced-command SSH receivers (no `NOPASSWD` sudoers) to write `/srv/agent/ABORT` on `app-01` and `bkup-01` and execute `systemctl stop/mask restic-backup.service` `[E-12]`.

### 3.4 Management & Restore Zone (`mgmt-01`, `restore-01`, `P-4`, `P-5a`, `P-5b`, `P-6`)
- **Out-of-Band Detection & Pollers:** `evaluator.service` (running as non-login `rrb-m3`) pulls full-listing diffs every ≤30 s across both `app-01` and `db-01` as the sole S1 verdict authority `[E-11]` (`549e1df`). `poller-fwjournald.timer` pulls `fw-01` kernel journal drops with cursor deduplication `[E-14]`, and `poller-azactivity.timer` queries Azure Log Analytics (`StorageBlobLogs`) using `mgmt-01`'s Managed Identity to capture `DeleteBlob` denials `[E-13]`. Following the `E-20` silent-empty-backup incident, snapshot-integrity verification & event emission (`7ce3963`) was added so backup freshness can no longer mask an empty tree.
- **Dashboard & Verbatim Policy Sync (`P-5b`):** `dash/puller.py` validates local records for the loopback Flask JSON API on `:8443`; Grafana on `:3000` is the dashboard (`D-20`). Infinity compares alert and policy strings server-side, a deviation from the original browser-side MATCH requirement. `tools/policy_sync.py --check` checks policy drift (`E-19`).
- **Isolated Recovery (`P-6`):** `restore-01` stays deallocated between drills and restores by pinned immutable version ID, emitting `restore/1` timestamps (`E-15`: warm VM, 321/321 baseline checksums). The successful E-17 rebuild playbook took 10m35s after provisioning and earlier attempts.

---

## 4. Traceability Matrix (P-1…P-7)

Synced with `evidence/E-REGISTER.md` (5-column body format per master plan; remaining `PENDING` cells closed at D4–D6):

| Policy | Control | Test | Alert | Evidence |
|--------|---------|------|-------|----------|
| **P-1** — Backup isolation & credential asymmetry | Pull-only `sshfs` over port 22; `fw-01` UDR + `nftables` named-set drop; zero prod-initiated flows; port 873 purged | `T-P1-udr-transit`, `T-P1-pull-only`, `T-P1-fw-drop` | `P-5a` `fw-drop` | `[E-01]`, `[E-02]`, `[E-03]`, `[E-14]` |
| **P-2** — Immutability & retention | Azure Blob `strrbhub/worm-backups` version-level WORM (30-day locked retention, `D-16`); append-only `restic` | `T-P2-worm`, `test_snapshots_schema.py` | `P-5a` `blob-delete-attempt` | `[E-04]`, `[E-05]`, `[E-06]`, `[E-07]`, `[E-09]`, `[E-13]` |
| **P-3** — Least-privilege backup identity | Managed Identity (`D-18`) + shared-key disabled + default-deny storage FW; chrooted `internal-sftp` read-only pull user; `sp=c` gate artifact | `T-P3-leastpriv`, `tools/sas_check.sh` | `P-5a` `credential-abuse` _(fixture only, emitter pending)_ | `[E-05]`, `[E-06]`, `[E-07]`, `[E-14]` |
| **P-4** — Privileged access hardening | MFA enforcement for administrative access paths requires verification; SSH MFA was rolled back | Access-path verification pending (`evidence/mfa-audit.md`) | N/A (preventive) | _PENDING `[E-10]`_ |
| **P-5a** — Detection thresholds | `mgmt-01` evaluator full-listing diff ≤30 s (>200 files/10 min); `fw-journald` & Log Analytics pollers | `test_m3_pull.py`, `test_poller_azactivity.py`, `test_deny_alerts.py`, live S1/S2/S4 drills | `mass-change`, `blob-delete-attempt`, `fw-drop`, `credential-abuse` | `[E-11]`, `[E-13]`, `[E-14]` |
| **P-5b** — Alert delivery & verbatim policy | Single-source `lib/policy_render.py` + `policies/alert_policy.txt`; policy sync; Grafana server-side comparison (D-20 browser-side deviation); ≤120 s delivery | `test_policy_render.py`, `test_policy_sync.py` | All `alert/1` records | `[E-11]`, `[E-19]` _(pending dash SS: E-16)_ |
| **P-5c** — Fail-safe abort & quarantine | Two-host `/srv/agent/ABORT` flag (pre-flight + between-batches `rc=3`) + `systemctl mask`; ≥2 clean generations retained | `test_abort_gate.py`, live two-host abort drill | `sensor-offline`, `sensor-suppressed` | `[E-09]`, `[E-12]` |
| **P-6** — Recovery assurance | Isolated `restore-01` in `snet-mgmt` restoring by WORM version ID; `restore/1` RTO stream + SHA-256 baseline check + `bkup-01` rebuild drill + snapshot-integrity check | `test_restore_events.py`, S3 timed drill, `bkup-01` rebuild drill | N/A (`restore/1` + integrity events `7ce3963`) | `[E-08]`, `[E-15]`, `[E-17]`, `[E-20]` |
| **P-7** — Audit & evidence | Committed JSONL/log artifacts registered in `evidence/E-REGISTER.md` with unique IDs and commit hashes | `test_alert_record_schema.py`, G0–G6 gate audits (168+ tests green) | All `alert/1` + `deny/1` | `[E-01]`–`[E-20]` |

---

## 5. Demo Results S1–S4 & Timings (Live G2–G4 Captured; D6 Final Dry-Run Pending)

The live demo follows a single chronological storyline (*"one bad afternoon, told in order"*, scripted in `demo/script.md`). Live results recorded on Azure as of 2026-12-17:

| Scenario / Card | Act | Trigger Executed | Measured Result & Timing | Policy & Target | Evidence |
|-----------------|-----|------------------|--------------------------|-----------------|----------|
| **S1 — Ransomware on `app-01`** | Act 1 | `tools/cryptlock_lite.py --max-files 250` at `06:37:08Z` on `/srv/pubfiles` (321-file baseline, `/etc/hosts` unchanged) | `mass-change` `alert/1` emitted at `06:37:21.25Z` (**13.1 s latency**, 0 policy drift); `/srv/agent/ABORT` created on `app-01` & `bkup-01`, `restic-backup.service` masked & inactive; live between-batches abort (`07:02:22Z`, `rc=3`) left `db-01` at 27 snapshots (count alone does not prove content integrity) | `P-5a`, `P-5b` (≤120 s), `P-5c` (≥2 clean gens) — **PASS** | `[E-09]`, `[E-11]`, `[E-12]` |
| **S2 — Delete the backups (WORM)** | Act 2 | Scratch overwrite/delete (`E-04`); witnessed ARM lock ceremony (`07:49Z`, `E-06`); `T-P2-worm` post-lock probe from `bkup-01` MSI (`16:00Z`, `E-07`); `DeleteBlob` alert via Log Analytics (`E-13`) | `worm-backups` locked until 2027-01-15 (`E-06`); `T-P2-worm` passed (`E-07`: upload OK, overwrite preserved prior immutable version, delete denied **HTTP 409** `RequestId ae3736cb`); Log Analytics emitted `blob-delete-attempt` `alert/1` (`E-13`). _120-second Azure ingestion latency end-to-end check pending D6 dry run._ | `P-2`, `P-5a`, `P-5b` — **PASS (WORM + alert; latency check D6)** | `[E-04]`, `[E-05]`, `[E-06]`, `[E-07]`, `[E-13]` |
| **S4 — Backup account & network abuse** | Act 3 | `app-01 → bkup-01:22` SSH attempt at `06:35:13Z`; `bkup-01 → app:873` probe | `fw-01` dropped `app-01 → bkup-01:22` (`deny` counter incremented); `poller-fwjournald` wrote `deny/1` at `06:35:44Z` (**31 s**); verbatim `P-5a` `fw-drop` `alert/1` emitted at `06:35:51.65Z` (**38.7 s end-to-end**); port 873 timed out (`E-03`). _Credential-abuse alert emitter pending M3 backlog._ | `P-1`, `P-3`, `P-5a`, `P-5b` (≤120 s) — **PASS (fw-drop)** | `[E-03]`, `[E-14]` |
| **S3 — Timed restore drill** | Act 4 | Warm-VM S3 restore on `restore-01` (`E-15`: cutoff `12:05Z`, 45 WORM blobs) + full `bkup-01` death-and-rebuild drill (`E-17`: 98 pinned immutable blob versions) | Warm-VM S3 restored snapshot `c14422b81048` and verified **321/321 (100%) baseline SHA-256 checksums** (`4 s` script time, cold-boot excluded, `E-15`). The successful rebuild playbook took **10m35s** after provisioning and a failed attempt, with **100% exact baseline match** on both trees (`E-17`); full elapsed recovery from VM deletion was longer. | `P-6` (RTO ≤30 min, 100% SHA-256 match) — **warm-VM restore verified; full recovery timing not established** | `[E-08]`, `[E-15]`, `[E-17]` |

---

## 6. Evidence Register (`E-01`…`E-20`)

Synced from `evidence/E-REGISTER.md`; E-10 access-path verification, E-16 dashboard evidence and E-18 final dry run remain pending.

> **Numbering note:** After the 2026-12-16 rebase onto `main`, M1's transit evidence holds `E-01`/`E-02`, and M5's policy freeze + `policy_sync` artifacts are canonical **`E-19`** (pre-rewrite commits `1588e11`/`efb2ffd` retain their original `[E-01]`/`[E-02]` tags in git history).

| ID | Timestamp (UTC) | Artifact Summary | Policy | Act / Card | Commit / Ref |
|----|-----------------|------------------|--------|------------|--------------|
| **E-01** | `2026-12-13T04:05Z` | G1 transit proof: `app-01→db-01:5432` RST via `fw-01` + `app-01→db-01:22` timeout (`nft` policy drop) | `P-1` | Act 0 | M1 (`main`) |
| **E-02** | `2026-12-13T04:20Z` | `T-P1-udr-transit` GREEN: UDRs on `snet-app`/`snet-db`/`snet-backup`, `fw-01` NIC IP forwarding ON | `P-1` | Act 0 | M1 (`main`) |
| **E-03** | `2026-12-13T13:40Z` | Cross-sub transit proof: `mgmt→app:22` OPEN, `app→bkup:22` DROPPED (4 pkts logged), `bkup→prod:22` OPEN, `bkup→app:873` timeout | `P-1` | Act 0 / S4 | M1 (`main`) |
| **E-04** | `2026-12-13T14:45Z` | WORM scratch validation (`scratch`/`scratch2` on `strrbhub`): version-level immutability retains all versions across overwrite (`201`) & marker-delete (`202`) | `P-2` | S2 rehearsal | M1/M2 (`main`) |
| **E-05** | `2026-12-13T14:50Z` | Production container `worm-backups` live: version-level WORM + 30 d policy, default-deny storage FW, shared-key disabled, Managed Identity scoped | `P-2`, `P-3` | Act 0 / S2 | M1/M2 (`main`) |
| **E-06** | `2026-12-16T07:49Z` | WORM 30-day container **lock ceremony** (`Unlocked→Locked`, immutable until 2027-01-15, witnessed by M3 `@umarhyl` truthfully recorded); policy-shorten rejected; delete denied HTTP 409 `BlobImmutableDueToPolicy` (`RequestId 07a07fee`); post-lock `worm-copy` OK | `P-2` | Act 2 / S2 | `1531dec` / `ba79f51` |
| **E-07** | `2026-12-16T16:00Z` | `T-P2-worm` post-lock pass from `bkup-01` MSI: upload OK, overwrite preserved prior immutable version, delete DENIED HTTP 409 (`RequestId ae3736cb`). Full log: `evidence/E-07-worm-postlock.md` | `P-2` | Act 2 / S2 | `main` (`E-07-worm-postlock.md`) |
| **E-08** | `2026-12-15T07:01Z` | Act-0 SHA-256 baseline manifests: `/var/lib/rrb/baselines/app-01.sha256` (321 decoy files) + committed `evidence/act0-baseline/pubfiles.sha256` & `dbdumps.sha256` (3 dumps) | `P-6` | Act 0, Act 4 / S3 | `b58cb23` / `ba79f51` |
| **E-09** | `2026-12-16T07:01Z` | `restic snapshots` shows 27+ generations (`prod-01` & `db-01`); `worm-copy.service` active via Managed Identity (`D-18`), 80 blobs uploaded. **Amended 2026-12-17 (`E-20`):** pre-attack snapshots verified full-content; Dec-16 07:00–Dec-17 07:00 affected by stale bind mount (recovered). | `P-2`, `P-5c` | Act 0, Act 1, Act 4 | `187cdbb` / `34beccf` |
| **E-10** | _PENDING_ | Verify MFA enforcement and bypass paths for Azure administration, SSH and Grafana; see `evidence/mfa-audit.md`. SSH MFA was rolled back. | `P-4` | G2 | _PENDING_ |
| **E-11** | `2026-12-16T06:37Z` | Live S1 mass-change detection: `cryptlock_lite.py --max-files 250` (12/12 scope & 3/3 kill-switch tests green) → `mass-change` `alert/1` in **13.1 s** (≤120 s, verbatim `P-5a`, 0 drift) | `P-5a`, `P-5b` | Act 1 / S1 | `b563b3e` / `9a5acfe` |
| **E-12** | `2026-12-16T07:02Z` | Live two-host abort & between-batches proof: `/srv/agent/ABORT` on `app-01` & `bkup-01`, `restic-backup.service` masked & inactive, wrapper pre-flight & between-batches `rc=3`, `db-01` unchanged at 27 snapshots, zero `NOPASSWD` sudoers | `P-5c` | Act 1 / S1 | `c31cfe7` / `6b22535` |
| **E-13** | `2026-12-16T05:51Z` | Log Analytics `poller-azactivity.timer` captured `DeleteBlob` 403 denial (`b383785b-601e-0013-3d1c-8de573000000`) → `blob-delete-attempt` `alert/1` (post-lock 409 recorded in `E-06`/`E-07`; Azure latency pending) | `P-2`, `P-5a` | Act 2 / S2 | `8a20b56` / `9a5acfe` |
| **E-14** | `2026-12-16T06:35Z` | Live S4 firewall drop: `app-01→bkup-01:22` blocked → `deny/1` (31 s) → verbatim `P-5a` `fw-drop` `alert/1` in **38.7 s** end-to-end (≤120 s) | `P-1`, `P-5a` | Act 3 / S4 | `9a5acfe` |
| **E-15** | `2026-12-16T12:39Z` | Warm-VM S3 drill on `restore-01`: reconstructed 45 WORM blobs at cutoff `12:05Z`, `restic check` passed, restored `c14422b81048`, **321/321 baseline checksums verified** (`4 s` script time, cold-boot excluded; `evidence/m4-restore-20261216.jsonl`) | `P-6` | Act 4 / S3 | `cbc6e00` |
| **E-16** | _PENDING_ | Grafana dashboard screenshot, policy comparison and live `policy_sync --check` (document D-20 deviation) | `P-5b`, `P-7` | Act 0–5 | _PENDING (M4)_ |
| **E-17** | `2026-12-17T05:38Z` | `bkup-01` death & rebuild drill: VM+disk deleted, rebuilt from locked WORM only (98 pinned immutable blob versions, escrowed passwords); `restic check` PASS both repos; **100% baseline match both trees; successful playbook 10m35s**, excluding provisioning and earlier attempts; 3 real bugs fixed w/ TDD (168/168 green). Full log: `evidence/E-17-bkup-rebuild-drill.md` (`stop-all.sh` proof pending) | `P-6`, `P-7` | Ops / D4–D5 | `9c0ed6d` |
| **E-18** | _PENDING_ | Final D6 dry-run timing log + `demo-freeze` tag verification | `P-7` | G6 | _PENDING (M5)_ |
| **E-19** | `2026-12-14` / `2026-12-16` | Frozen `policies/policy.md` + `policies/alert_policy.txt` (7 verbatim entries, byte-identical to `f033d50`) + golden fixtures for all 7 alert types + `tools/policy_sync.py --check` (0 drift, 7 clauses, 14 records) | `P-5b`, `P-7` | Act 0 / G0–G1 | `8740d64` (`de408a7`, `7acf453`) |
| **E-20** | `2026-12-17T07:09Z` | Silent backup-failure incident (RESOLVED): stale bind mount on `app-01` caused empty-tree snapshots Dec-16 07:00–Dec-17 07:00 (freshness ≠ content); pre-attack data & WORM intact; remounted & restored from `fa4b784e`, fresh full-content backup `3dcb6f78` (333 entries) verified, snapshot-integrity verifier added (`7ce3963`). Full log: `evidence/E-20-silent-backup-failure.md` | `P-6`, `P-7` | Ops / post-rebuild validation | `34beccf` / `7ce3963` |

---

## 7. Cost Ledger & Operations Discipline

### 7.1 Azure for Students Cost Ledger (`ops/cost-ledger.csv`)

Rashomon runs on Azure for Students subscriptions (USD 100 credit/member; target spend ≤USD 15/member). Because Azure continues billing stopped VMs unless explicitly **deallocated**, daily spend is tracked in `ops/cost-ledger.csv`:

| Date | Est. Cost (USD) | VM-Hours | VMs Running | Operational Note |
|------|-----------------|----------|-------------|------------------|
| `2026-12-10` | `$0.60` | 12 | 2 | G1 infra build: `fw-01` + `app-01` (`B2ats` free-tier compute, `B2s` billed) |
| `2026-12-11` | `$0.70` | 24 | 2 | Idle-running while quota blocked (**lesson logged:** should have deallocated immediately) |
| `2026-12-12` | `$0.70` | 24 | 2 | Idle-running while team resolved split-subscription quota (`D-11`) |
| `2026-12-13` | `$2.00` | 42 | 5 | D1–D2 full build: `db`/`bkup`/`mgmt` up ~10 h + `app-01` billed (~`$0.048`/h); snapshots & storage ~`$0.02` |
| `2026-12-14` | `~$0.50` | 10 | 5 | Session-based run with post-session deallocation enforced |
| `2026-12-15`–`16` | _pending close_ | — | — | M6 closing from Azure Cost Management before D6 freeze |
| **Subtotal (logged)** | **`~$4.50`** | **112** | — | _Final total updated at D6 (`E-18`)_ |

### 7.2 Operations Discipline, Rebuild Drill (`E-17`), & Incident Response (`E-20`)

- **Deallocation discipline (`ops/stop-all.sh`):** All VMs (`fw-01`, `app-01`, `db-01`, `bkup-01`, `mgmt-01`, `restore-01`) are stopped via `az vm deallocate` (`ops/stop-all.sh` or Azure Portal/CLI) at the end of every work session—never OS-level `shutdown`, which keeps compute billing active. `restore-01` remains deallocated except during active S3 restore drills.
- **Ansible boundaries (`D-10`):** Ansible runs agentlessly over SSH from `mgmt-01` (`P-1`-clean) strictly for bootstrap, config, reset-between-rehearsals, and the `bkup-01` rebuild drill—**never** for live demo Acts 1–4. Every playbook has a raw command-line fallback in `docs/runbook.md`.
- **`bkup-01` death-and-rebuild drill (`E-17`, PASS):** On 2026-12-17, `bkup-01` (VM + disk) was destroyed and reconstructed from scratch using only the git repo, printed off-repo password escrow, and 98 pinned immutable blob versions from `strrbhub/worm-backups`. Both `prod-01` and `db-01` passed `restic check` with **100% exact baseline match**; the successful playbook took **10m35s** after provisioning and a failed attempt, so this is not the complete recovery time. The drill exposed three real infrastructure bugs (`sshfs` daemonized under systemd cgroups, apt-mirror assumption on no-egress `bkup-01`, and identity-role chain), all fixed with TDD (`2aefff9`, `a3ce073`, `9314ced`; suite 168/168 green).
- **Silent backup-failure incident (`E-20`, RESOLVED):** Post-rebuild validation caught a stale bind mount on `app-01` (left over from Dec-16 attack cleanup) that caused empty-tree snapshots from Dec-16 07:00 to Dec-17 07:00—demonstrating that *backup freshness ≠ backup content*. Pre-attack snapshots and WORM copies were unaffected; the tree was restored from `fa4b784e`, a full-content snapshot (`3dcb6f78`, 333 entries) was verified, and M3 added automated snapshot-integrity verification & event emission (`7ce3963`).

---

## 8. Limitations & Deliberate Trade-Offs

### 8.1 Accepted Scope Limits & Azure Constraints (Planned)

- **Low-and-slow ransomware below threshold:** Detection (`P-5a`) triggers at >200 modified files within a 10-minute sliding window. A stealth adversary below this rate is not detected (stated in PRD non-goals) to keep false positives near zero without a full SIEM.
- **DB threshold limitation (`D-21`, `E-21`):** The DB watched tree has only three dumps; even changing all three remains below the >200-file threshold and does not trigger mass-change abort. Both trees are monitored and recovery was verified, but this is not equivalent to detecting the DB attack.
- **24-hour RPO (non-CDP):** Backups are scheduled pulls, not continuous data protection (`P-6`).
- **No PIM/JIT elevation on Azure for Students (`P-4`):** Azure for Students does not include Entra ID P2 (PIM) or Defender for Cloud JIT VM access — with MFA enforcement across administrative access paths still pending verification (`E-10`); SSH currently uses keys.
- **Single-NIC `fw-01` (`D-12`):** Azure B-series VMs (`Standard_B2ats_v2`) impose a single-NIC cap, so zone boundaries use `nftables` named sets (`ip saddr` / `ip daddr`) with symmetric UDRs and `nsg-edge` allow-transit instead of interface pairs.
- **Split-subscription hub-spoke hosting (`D-11`, `D-14`) & B2ats sizing:** Azure for Students caps each subscription at 6 vCPUs; splitting `fw/app/db` (hub) and `bkup/mgmt/restore` (peer) preserves the full 5-VM zoned topology within student cost discipline.
- **Version-level WORM restore semantics (`D-16`):** Because version-level immutability allows moving the `latest` pointer while retaining all prior versions, restore must explicitly select by immutable version ID.
- **Time-boxed sprint bastion NSG widening (`D-17`):** `allow-ssh-admin` on `nsg-peer-edge` was temporarily widened to `*` during the build sprint due to IP churn (mitigated by key-only SSH on port 22); hard expiry to re-tighten to per-admin `/32` IPs before demo/report freeze (no later than 2026-12-21).

### 8.2 Recorded Deviations from Frozen Policy (Honest Log)

Two deployment-sequence deviations from the frozen clauses are recorded here rather than hidden, with their mitigations and rationale:

**P-2 — "locked before first upload."** The deployed sequence was scratch-validation-first (`E-04`, throwaway containers proved the WORM semantics: overwrite→version-retention, delete→marker-only before any real data existed), then real `worm-copy` uploads (`E-09`: 80 blobs + per-run logs at 07:01 UTC), then the witnessed lock ceremony (`E-06`: 07:49 UTC). The 48-minute unlocked-with-real-data window deviates from the clause's letter. Mitigating factors: the storage account firewall is default-deny (only the two peer subnets), shared-key access is disabled, and the scratch validation exercised the exact failure modes the clause's ordering rule guards against before any real upload. The deviation is recorded in the `E-06`/`E-09` timeline so a grader can verify every timestamp.

**P-3 — "create-only, no read or delete rights."** The deployed WORM copy step authenticates via `bkup-01`'s managed identity holding `Storage Blob Data Contributor` (read/write/delete data-plane rights, scoped to the one storage account) rather than the create-only SAS the clause names. Rationale (`D-18`): `azcopy`'s copy preflight requires read rights the `sp=c` SAS lacks — established empirically (`azcopy` + `sp=c` fails with `AuthorizationPermissionMismatch`; raw REST PUT with `sp=c` works; `azcopy` + managed identity works). Mitigations: the WORM immutability policy — locked at `E-06` — makes delete operations fail with HTTP 409 `BlobImmutableDueToPolicy` regardless of the identity's theoretical rights (proven live during the ceremony), so the least-privilege *guarantee* (backups cannot be deleted before retention expiry) is enforced at a stronger layer than the identity's permission set. The `sp=c` SAS remains in the pipeline as the `sas_check.sh` gate-test artifact. Residual risk: the identity could read backup data from `bkup-01` — accepted, as `bkup-01` is the backup zone itself and holds the data locally.

_TODO (D5): finalize scope-limit list above after D4 rehearsal numbers._

---

## 9. Appendix: MITRE ATT&CK / NIST CSF Map & CryptLock-Lite Safety Note

### 9.1 MITRE ATT&CK & NIST CSF 2.0 Compact Mapping

| Attack Card / Act | MITRE ATT&CK Technique | NIST CSF 2.0 Category | Rashomon Control & One-Sentence Justification |
|-------------------|------------------------|-----------------------|-----------------------------------------------|
| **S2 (Act 2)** — Delete the backups | **`T1490` — Inhibit System Recovery** | `PR.DS-10` (Data-in-use/at-rest integrity), `DE.CM-09` (Computing/storage monitoring) | **Justification:** Attempting to delete or overwrite recovery blobs directly inhibits system recovery, so Rashomon enforces locked Azure Blob version-level WORM (`strrbhub/worm-backups`, 30-day retention, `E-06`) and alerts on every `DeleteBlob` attempt via Log Analytics (`P-2`, `P-5a`). |
| **S1 (Act 1)** — Ransomware on `app-01` | `T1486` — Data Encrypted for Impact | `DE.CM-09` (Anomaly detection), `RS.MI-01` (Containment) | Out-of-band `mgmt-01` evaluator detects >200 file changes/10 min in 13.1 s (`E-11`) and triggers two-host `ABORT` + `systemctl mask` quarantine (`E-12`) so ≥2 clean generations survive (`P-5a`, `P-5c`). |
| **S4 (Act 3)** — Prod→bkup lateral attempt | `T1021.004` — Remote Services: SSH | `PR.IR-01` (Network segmentation), `DE.CM-01` (Network monitoring) | `fw-01` UDR + `nftables` default-drop blocks any prod-initiated SSH toward `bkup-01` and logs the drop to `poller-fwjournald` within 38.7 s end-to-end (`P-1`, `P-5a`, `E-03`, `E-14`). |
| **S4 (Act 3)** — Backup credential abuse | `T1078` — Valid Accounts | `PR.AA-05` (Least privilege), `PR.AA-03` (MFA) | Production holds zero backup credentials; `bkup-01` uses scoped Managed Identity (`D-18`) over a default-deny storage firewall with shared-key disabled, and administrative MFA enforcement remains pending verification (`P-1`, `P-3`, `P-4`). |
| **S3 (Act 4)** — Timed restore drill | *(Recovery countermeasure to `T1486`/`T1490`)* | `RC.RP-01`, `RC.RP-03` (Recovery execution & integrity verification) | Isolated `restore-01` recovers by immutable version ID within ≤30 min RTO and verifies 100% SHA-256 checksum match against the anchored Act-0 baseline (`P-6`, `E-08`, `E-15`). |

### 9.2 CryptLock-Lite Safety Note Summary

Full safety note lives in `docs/cryptlock-safety-note.md`. `tools/cryptlock_lite.py` (~120 lines; earlier drafts referenced `cryptlock_demo.py`) is a sanctioned classroom simulator used solely for Act 1 (S1):

- **Hard scope pinning:** `ALLOWED_ROOT = Path("/srv/pubfiles")` is hardcoded and cannot be overridden via CLI; symlinks are skipped (`followlinks=False`) and every path is verified with `resolve().relative_to(ALLOWED_ROOT)` so `/`, `/etc`, `/home`, and `/srv/agent` are unreachable (12/12 scope unit tests green in `tests/test_cryptlock_scope.py` `[E-11]`).
- **Triple kill switch:** Checked before start and before every file encrypted (3/3 unit tests green): (1) `/srv/pubfiles/STOP` file halts immediately; (2) hard `MAX_RUNTIME_S = 30.0` s cap; (3) hard `MAX_FILES = 500` cap (CLI flags can only lower caps, never raise them).
- **Honest behavior & deliberate omissions:** Encrypts synthetic decoy files with AES-256-GCM (`*.cryptlock`) and writes `README_DEMO.txt` (*SANCTIONED CLASS-PROJECT DEMO STRAIN*). Deliberately has **zero persistence**, **zero network/C2 imports**, **zero lateral movement**, and **zero anti-analysis**; copied to `/tmp/` only for coordinated drills and deleted immediately afterward.
