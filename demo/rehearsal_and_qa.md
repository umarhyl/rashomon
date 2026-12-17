# Rehearsal #1 Log, Oral Walkthrough & Adversarial Q&A (D4–D5 / G5)

**Director / Facilitator:** M5 (`@queenta-wijaya`)
**Reference Script:** `demo/script.md`
**Gate G5 Pass Criteria:**
1. Chronological Rehearsal #1 (Acts 0–5, no skips) completed and timed.
2. **All 6 members (M1–M6)** can explain **every Act (0–5)** on demand (individual grading).
3. Adversarial Q&A completed with zero member freeze-ups.
4. Fallback demo video recorded and verified.

---

## 1. Rehearsal Timing Log (Acts 0–5)

Record actual wall-clock durations and `restore/1` RTO timestamps during **Rehearsal #1 (D4)** and **Final Dry Run (D6)**. If Act 4 RTO approaches 30 min, M2 shrinks the decoy dataset before D6.

| Act | Scenario / Focus | Target | Rehearsal #1 (D4) | Final Dry Run (D6) | Notes / Fixes Needed |
|-----|------------------|--------|-------------------|--------------------|----------------------|
| **Act 0** | Baseline, zones, `policy_sync --check` | 2.5 min | _PENDING_ | _PENDING_ | |
| **Act 1** | **S1** — `cryptlock_lite.py` → alert ≤120 s → abort | 3.5 min | _PENDING_ | _PENDING_ | Live G3 benchmark: 13.1 s alert latency (`E-11`) |
| **Act 2** | **S2** — WORM `DeleteBlob` HTTP 409 → alert | 2.5 min | _PENDING_ | _PENDING_ | Verify Azure Log Analytics ingestion latency |
| **Act 3** | **S4** — `fw-01` drop + SAS scope abuse | 3.0 min | _PENDING_ | _PENDING_ | Live G3 benchmark: 38.7 s end-to-end (`E-14`) |
| **Act 4** | **S3** — Timed restore to `restore-01` + SHA-256 | 10–15 min (max ≤30 min) | _PENDING_ | _PENDING_ | Authoritative RTO from `restore/1` stream (`E-15`) |
| **Act 5** | Debrief table + honest limitations | 2.5 min | _PENDING_ | _PENDING_ | |
| **TOTAL** | Full chronological run | ~24–27 min | _PENDING_ | _PENDING_ | |

**Pre-Rehearsal Verification:**
- [ ] `python3 tools/policy_sync.py --check --alerts /var/lib/rrb/alerts/alerts.jsonl` → `0 drift`
- [ ] Grafana dashboard rendering live data, including policy comparison (`E-16`); disclose the D-20 browser-side MATCH deviation
- [ ] `D-17` check: `nsg-peer-edge` `allow-ssh-admin` re-tightened from `*` to per-admin `/32` IPs before D6 freeze
- [ ] Fallback video recorded cleanly (Acts 0–5)

---

## 2. Per-Person Oral Walkthrough Matrix (G5)

Every member must be able to explain any Act (not just their own workstream). Mark `PASS` / `RETRY` during D5 oral review.

| Member | Primary Role | Act 0 (Baseline) | Act 1 (S1 Detect+Abort) | Act 2 (S2 WORM) | Act 3 (S4 Abuse) | Act 4 (S3 Restore) | Act 5 (Debrief/Limits) | G5 Status |
|--------|--------------|------------------|-------------------------|-----------------|------------------|--------------------|------------------------|-----------|
| **M1** | Infra / `fw-01` | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |
| **M2** | Pipeline / WORM | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |
| **M3** | Adversary / Detection | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |
| **M4** | Restore / Dashboard | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |
| **M5** | Policy / Report / Demo | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |
| **M6** | Ansible / Ops | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ | _PENDING_ |

---

## 3. Adversarial Q&A Bank (Practice for All 6 Members)

Use these questions during the D5 adversarial drill. Keep answers under **30–45 seconds**, citing the relevant Policy (`P-x`), Decision (`D-xx`), or Evidence (`E-xx`).

### Q1. Why isn't port 873 (`rsync`) in your firewall rules?
- **Answer:** `rsync` is not in our stack (`D-03`). Backup pulls use a read-only `sshfs` mount over TCP port 22 (`internal-sftp` chroot), and `restic` backs up the local mount on `bkup-01` (`D-02`). We verified `bkup-01 → app-01:873` times out (`E-03`).

### Q2. Why does `fw-01` only have one NIC instead of one NIC per subnet?
- **Answer:** Azure B-series VMs (`Standard_B2ats_v2`) enforce a single-NIC cap (`D-12`). We enforce zone isolation using **nftables named sets (`ip saddr`/`ip daddr`)** combined with symmetric per-subnet UDRs pointing all inter-zone traffic through `fw-01` (`10.11.99.5`) and `ip_forward=1` (`E-01`, `E-02`).

### Q3. Why did you split the VMs across two Azure subscriptions?
- **Answer:** Azure for Students caps each subscription at 6 vCPUs (`D-11`, `D-14`). Splitting `fw/app/db` (6/6 cores, Hub `10.11.0.0/16`) and `bkup/mgmt/restore` (Peer `10.12.0.0/16`) over cross-tenant VNet peering with symmetric UDRs preserves the exact 5-VM zoned topology without dropping `fw-01`.

### Q4. If an attacker gets root on `app-01`, can they delete or encrypt your backups?
- **Answer:** No (`P-1`, `P-2`, `P-3`). `app-01` holds zero backup credentials and cannot reach `bkup-01` (`fw-01` drops and logs `prod → bkup`, `E-03`, `E-14`). Even if an attacker compromised `bkup-01` itself, the remote copy in `strrbhub/worm-backups` is locked with 30-day version-level WORM (`E-06`), so deletes fail with HTTP 409 `BlobImmutableDueToPolicy`.

### Q5. What if the attacker kills the monitoring agent on `app-01` before encrypting files?
- **Answer:** Detection authority does **not** live on `app-01` (`D-04`). The `mgmt-01` evaluator pulls full-listing diffs over restricted SSH (`rrb-listing`) every ≤30 s. Failed listing polls trigger the fail-safe abort; killing an optional host sensor alone does not necessarily interrupt those polls and has not been shown to trigger abort independently.

### Q6. How do you stop an in-flight backup from backing up encrypted ransomware files?
- **Answer:** Two-layer fail-safe (`D-06`, `P-5c`, `E-12`): `mgmt-01` invokes restricted forced-command SSH receivers (zero `NOPASSWD` sudoers) to place `/srv/agent/ABORT` on `app-01` and `bkup-01` and run `systemctl stop/mask restic-backup.service`. The wrapper checks the flag pre-flight and between batches (exiting `rc=3`); atomic snapshots avoid partial commits, but content still needs verification (`E-20`).

### Q7. Why version-level WORM instead of container-level, and why must restore select by version ID?
- **Answer:** During scratch validation (`E-04`, `D-16`), non-versioned container immutability allowed overwrites (`HTTP 201`), whereas version-level immutability retains every prior version across both overwrites and marker-deletes (`HTTP 202`). Because an attacker could still move the `latest` pointer, restore **must** select the clean snapshot by **immutable version ID**.

### Q8. Policy P-2 says "locked before first upload," yet `E-09` uploaded 48 minutes before `E-06` locked. Isn't that a violation?
- **Answer:** Yes — we documented that 48-minute window honestly in Report §8.2 rather than hiding it. Before any real data existed, scratch validation (`E-04`) proved the exact WORM semantics, the storage firewall was default-deny with shared-key disabled, and the lock was permanently applied at `07:49Z` (`E-06`, immutable until 2027-01-15).

### Q9. Policy P-3 says "create-only (`sp=c`) SAS," so why does `worm-copy` use `bkup-01`'s Managed Identity?
- **Answer:** Empirical testing (`D-18`) showed `azcopy`'s copy preflight requires read rights that `sp=c` lacks (`AuthorizationPermissionMismatch`). Using `bkup-01`'s Managed Identity avoids storing static secrets on disk while the **locked WORM policy (`E-06`)** enforces non-deletability (`HTTP 409`) at a stronger control-plane layer than the identity's permissions. `sp=c` is retained for `sas_check.sh`.

### Q10. Why restore to `restore-01` in `snet-mgmt` instead of restoring directly onto `app-01`?
- **Answer:** Writing clean data back onto a host just proven compromised (`app-01`) muddies containment and risks immediate re-encryption (`D-09`). Restoring to a clean, isolated `restore-01` in `snet-mgmt` and verifying 100% SHA-256 match against the off-prod Act-0 baseline (`E-08`) proves clean recovery (`P-6`).

### Q11. How do you guarantee alert text never drifts from the security policy?
- **Answer:** `policies/policy.md` and `policies/alert_policy.txt` were frozen at D0 (`E-19`). Alert producers use `lib/policy_render.py`, and `tools/policy_sync.py --check` checks for drift. Grafana's Infinity datasource compares the alert and policy strings server-side; this differs from the original browser-side MATCH requirement (`D-20`).

### Q12. What attacks does Rashomon *not* stop?
- **Answer:** Report §8.1 records attacks at or below 200 changed files per 10 minutes, the 24-hour RPO, and the lack of JIT/PIM. The DB tree has only three dumps, so even changing all three does not trip the mass-change threshold (`D-21`, `E-21`). MFA enforcement across administrative access paths remains to be verified (`E-10`).

### Q13. What happened in the `E-20` silent backup-failure incident, and how did you fix it?
- **Answer:** During post-rebuild validation (`E-20`), we discovered a stale bind mount on `app-01` left by post-attack cleanup caused Dec-16 07:00–Dec-17 07:00 snapshots to capture an empty tree while appearing "fresh." Pre-attack snapshots and locked WORM copies were untouched; we remounted, restored from `fa4b784e`, verified a fresh 333-entry snapshot (`3dcb6f78`), and added automated snapshot-integrity verification (`7ce3963`) because **backup freshness ≠ backup content**.

### Q14. Did you actually prove `bkup-01` can be rebuilt from scratch if destroyed?
- **Answer:** The drill recovered both trees from 98 pinned immutable WORM blob versions and achieved 100% baseline matches (`E-17`). The successful playbook ran for 10m35s, after VM provisioning, configuration, and a failed attempt; it does not measure the complete recovery time from deletion. Three bugs exposed by the drill were fixed.
