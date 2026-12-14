# Rashomon (ラショウモン) — Ransomware-Ready Backup

**Course:** Network Security (ET234302) — Final Project (Idea 8)
**Institution:** Institut Teknologi Sepuluh Nopember (ITS), FTEIC — Odd Semester 2026/2027
**Report Owner:** M5 (`@queenta-wijaya`) · **Status:** D1 Rolling Draft (Sections 1–2 drafted; Sections 3–9 rolling D2–D6)

---

## 1. Executive Summary & Architecture

### 1.1 Executive Summary

Modern ransomware targets production workloads first and backup infrastructure second. Conventional backup deployments routinely fail under compromise for four structural reasons: (1) production hosts hold push-based backup credentials that attackers reuse to erase or encrypt backups; (2) "immutable" directories stored on a backup server remain deletable by root on that server; (3) host-based detection agents run on compromised machines where attackers can silence them; and (4) recovery procedures are rarely timed or verified end-to-end.

**Rashomon** (*Ransomware-Ready Backup*, RRB) is a zoned backup and recovery architecture deployed on Microsoft Azure that assumes production will be compromised and renders that compromise survivable. Its core guarantee is summarized in one sentence:

> **A clean copy survives, and the restore is timed.**

Specifically, Rashomon enforces four defense-in-depth invariants:

1. **Pull-only isolation & credential asymmetry (`P-1`, `P-3`):** Production hosts (`app-01`, `db-01`) run no backup agent, hold no backup credentials, and initiate zero flows toward the backup zone. `bkup-01` pulls watched trees over a read-only `sshfs` mount on TCP port 22 using a restricted, chrooted `internal-sftp` account whose private key exists only on `bkup-01`. Port 873 (`rsync`) is absent from the stack.
2. **Control-plane immutability (`P-2`):** Local append-only `restic` snapshots (with `forget`/`prune` disabled during the protection window) are replicated into an **Azure Blob Storage WORM** container (`worm-backups`) with a **30-day container-level time-based retention policy**, permanently locked via Azure Portal/ARM before first upload. The backup upload identity uses a create-only SAS (`sp=c`) that cannot read, list, overwrite, or delete blobs.
3. **Out-of-band detection & fail-safe abort (`P-5a`, `P-5b`, `P-5c`):** Detection authority resides in the management zone (`mgmt-01`), which pulls full-listing diffs of production watched trees every ≤30 s. When more than 200 files change within 10 minutes—or when storage deletions, dropped prod→bkup connections, or backup credential abuse occur—`mgmt-01` emits an alert within ≤120 s whose body is rendered **verbatim** from the frozen policy via `lib/policy_render.py` (`tools/policy_sync.py --check` = 0 drift) and triggers a fail-safe backup abort + quarantine so ≥2 clean generations remain intact.
4. **Timed, checksum-verified recovery (`P-6`, `P-7`):** Recovery restores from the WORM copy that survived a live deletion attempt onto a clean, isolated restore host in `snet-mgmt` using a freshly minted read-only SAS (`sp=rl`), targeting an RTO of ≤30 minutes (RPO 24 hours) with 100% SHA-256 checksum verification against the anchored Act-0 baseline.

### 1.2 Architecture & Zones Diagram

All five virtual machines operate inside a single Azure VNet (`10.11.0.0/16`) segmented into four zone subnets (`snet-prod`, `snet-bkup`, `snet-mgmt`, `snet-fw`). Per-subnet User-Defined Routes (UDRs) force inter-zone traffic through `fw-01` (`10.11.99.5`) with IP forwarding enabled. Because Azure B-series VMs (`Standard_B2ats_v2`) impose a single-NIC cap, `fw-01` enforces zone boundaries using **nftables named sets (`ip saddr` / `ip daddr`)** rather than multi-interface `iifname`/`oifname` pairs—a deliberate Azure constraint documented in our architecture decision log.

```mermaid
flowchart LR
    subgraph VNet["Azure VNet (10.11.0.0/16)"]
        subgraph Prod["snet-prod (Production Zone)"]
            APP["app-01<br/>Watched tree: /srv/pubfiles<br/>sshd :22 (chroot internal-sftp)"]
            DB["db-01<br/>DB dump tree<br/>sshd :22 (chroot internal-sftp)"]
        end

        subgraph FW["snet-fw (Firewall Zone)"]
            FW01["fw-01 (10.11.99.5)<br/>nftables named sets (saddr/daddr)<br/>UDR transit + logged DROP"]
        end

        subgraph Bkup["snet-bkup (Backup Zone)"]
            BKUP["bkup-01<br/>sshfs RO mount + restic (append-only)<br/>azcopy sync (sp=c SAS)<br/>ABORT flag gate"]
        end

        subgraph Mgmt["snet-mgmt (Management & Restore Zone)"]
            MGMT["mgmt-01<br/>Evaluator (≤30s diff, sole verdict)<br/>fw + Activity Log pollers<br/>Dashboard :8443 (local reader)<br/>Ansible control node"]
            RESTORE["restore-vm (per-drill)<br/>Clean isolated restore target<br/>Fresh read-only SAS (sp=rl)"]
        end
    end

    WORM[("Azure Blob Storage<br/>worm-backups<br/>30-day LOCKED WORM")]

    BKUP -- "Pull-only SSH/SFTP :22 (NEW)" --> FW01
    FW01 -- "Allowed NEW (bkup -> prod)" --> APP
    FW01 -- "Allowed NEW (bkup -> prod)" --> DB
    APP -. "Prod -> Bkup (DENIED & LOGGED)" .-> FW01

    MGMT -- "SSH :22 (eval diff / log pull / abort)" --> FW01
    FW01 -- "Allowed NEW (mgmt -> prod/bkup)" --> BKUP

    BKUP -- "HTTPS :443 create-only SAS (sp=c)" --> WORM
    WORM -- "HTTPS :443 fresh read SAS (sp=rl)" --> RESTORE
    MGMT -- "AAD Activity Log poll (:443)" --> WORM
```

### 1.3 Virtual Machine & Zone Inventory

| Host | Zone / Subnet | Primary Role | Inbound Allowed |
|------|---------------|--------------|-----------------|
| `fw-01` | `snet-fw` | Inline UDR router & `nftables` zone firewall (named sets, logged default drop) | Transit via UDR; SSH `:22` from `mgmt-01` |
| `app-01` | `snet-prod` | Production application host + decoy watched tree `/srv/pubfiles` | SSH `:22` only (from `bkup-01` & `mgmt-01`) |
| `db-01` | `snet-prod` | Production database host + scheduled DB dump tree | SSH `:22` only (from `bkup-01` & `mgmt-01`) |
| `bkup-01` | `snet-bkup` | Read-only `sshfs` puller, local `restic` repos, `azcopy` WORM uploader, abort gate | SSH `:22` from `mgmt-01` only |
| `mgmt-01` | `snet-mgmt` | Sole detection evaluator, fw/Activity Log pollers, Flask dashboard (`:8443`), chrony clock authority, Ansible control node | Admin HTTPS `:8443` / SSH `:22` (MFA-protected admin access) |
| `restore-vm` | `snet-mgmt` | Clean, isolated per-drill restore target for S3 timed recovery | SSH `:22` from `mgmt-01` only |

---

## 2. Security Policy (P-1…P-7, Verbatim Frozen)

The following policy clauses are copied **verbatim** from the frozen source of truth (`policies/policy.md`, signed off at D0). Every alert emitted by Rashomon embeds its policy ID in the title and renders the corresponding clause text verbatim via `lib/policy_render.py`, continuously verified by `tools/policy_sync.py --check` (0 drift) `[E-01]` `[E-02]`.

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

## 3. Controls per Zone & Policy (Rolling — D2–D4)

_TODO (D2–D4): Implementation narrative per zone (`snet-fw`, `snet-prod`, `snet-bkup`, `snet-mgmt`, Azure Blob WORM) citing `[E-xx]` evidence IDs._

---

## 4. Traceability Matrix (Rolling — D2–D4, Frozen D5)

_TODO (D2–D4): Sync final 5-column matrix (`Policy | Control | Test | Alert | Evidence`) from `evidence/E-REGISTER.md` into the report body._

---

## 5. Demo Results S1–S4 & Timings (Rolling — D4, Final Numbers D6)

_TODO (D4–D6): Insert S1–S4 outcomes, detection latencies, Act 0–5 rehearsal timings, and final D6 dry-run RTO + SHA-256 verification numbers._

---

## 6. Evidence Register (Rolling — Final Hashes D6)

_TODO (D6): Embed finalized `evidence/E-REGISTER.md` table with every `[E-xx]` linked to its verified git commit hash._

---

## 7. Cost Ledger & Operations Discipline (Rolling — D1–D6)

_TODO (D1–D6): Summarize Azure for Students credit usage from `ops/cost-ledger.csv`, `stop-all.sh` deallocation discipline, and `bkup-01` rebuild drill timing._

---

## 8. Limitations & Deliberate Trade-Offs (D5)

_TODO (D5): Document accepted scope limits (low-and-slow ransomware <200 files/10 min, 24 h RPO, Azure for Students JIT/PIM unavailability, single-fw-NIC nftables named-set design, B2ats VM sizing)._

---

## 9. Appendix: MITRE ATT&CK / NIST CSF Map & Safety Note (D4–D5)

_TODO (D4–D5): Compact MITRE ATT&CK / NIST CSF mapping (highlighting `T1490 — Inhibit System Recovery` for S2 deletion card with one-sentence justification) and one-page Safety Note for `cryptlock_demo.py`._
