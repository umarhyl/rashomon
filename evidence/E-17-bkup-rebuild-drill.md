# E-17 — bkup-01 death & rebuild drill (D4)

Status: **DONE** — executed 2026-12-17 by M1 (team-lead-approved ops drill;
Ansible-driven per D-10). RTO (live playbook start → verified restore):
**10 min 35 s** (05:28:07Z → 05:38:42Z), target ≤ 30 min (P-6).

## Scenario

bkup-01 — the backup host itself — is destroyed. Rebuild it from the only
surviving artifacts: the locked WORM container and the offline escrow.

## Timeline (UTC, 2026-12-17)

| Time | Event |
|---|---|
| 04:24:28 | **T0 — VM + OS disk deleted** (NIC kept: static 10.12.30.5, bkup-01NSG) |
| 04:26:09 | New VM created (same image `ubuntu-24_04-lts`, size `Standard_B2ats_v2`, same NIC/subnet) |
| 04:26–04:30 | **Identity gap closed**: system-assigned identity re-enabled (new principal `c4e733d9-…`), `Storage Blob Data Contributor` re-granted at strrbhub scope, verified; storage list from new VM → HTTP 200 |
| 04:30–04:31 | mgmt-01 ansible key restored; **host key cross-verified out-of-band** (control-plane waagent fingerprint == network keyscan), known_hosts updated on mgmt-01 + M1 laptop |
| 04:33–04:35 | bootstrap.yml applied (sshd hardening, base pkgs) — `--check` re-run: changed=0 |
| 04:35–05:16 | configure.yml applied: pinned packages pre-staged mirror-free (restic/sshfs .debs + azcopy tarball sha256-verified `36c87584…`), pull key regenerated + deployed to prod forced-SFTP, sshfs pulls established |
| 05:19–05:23 | Live run attempt 1: **failed** — rebuild-bkup's apt task hit the no-mirror-egress rule (bkup-01 reaches blob storage only, by design). Fixed (`update_cache: false`, commit on PR #27 branch); honest log retained |
| 05:28:07 | **RTO clock starts** — live `ansible-playbook playbooks/rebuild-bkup.yml` |
| 05:38:42 | **PASS** — rc=0, ok=32 changed=11 failed=0 |

## Field record (runbook template)

| Field | Recorded value |
|---|---|
| Drill date/time (UTC) | 2026-12-17, T0 04:24:28Z → verified 05:38:42Z |
| Operator / witness | M1 (GetRektBoy724) — team-lead-approved ops drill |
| Source WORM container | `https://strrbhub.blob.core.windows.net/worm-backups` (no SAS; MSI) |
| Selected blob version manifest SHA-256 | `964bb6e6122708d8f4822e3caa722b86614c0e3e218676bcdc579470280d2491` (98 entries: prod-01 51, db-01 47) |
| Anchored baseline SHA-256 (app / db) | app `9b8c0ea3dee7c2a3152b60a4dc6b07cf576fe239dbd882dd61e0a47d6d0c5a89` / db `10a7f8790374533ca764088e4bb8af0eb950a54a814daefa229825760c97e693` |
| Restic snapshot ID (app / db) | `c14422b810485ee2b7240f546df2e375d32d07829b831346bd191d4ccae31b61` / `b2c3254435b65d3c02123b026b4fa0b2b60f3c95eab9b8e2a0a4d1297bac4267` |
| Restore started / completed (UTC) | 05:28:07Z / 05:38:42Z |
| Elapsed time | **10 min 35 s (≤ 30 min: PASS)** |
| Restic check (app / db) | PASS / PASS |
| Checksum result (app / db) | exact match / exact match (321-file app tree + db dumps; no missing, changed, or extra) |
| Playbook run log | Ansible output archived in M1 session transcript (redacted: no secrets printed by design) |
| Evidence commit hash | (this commit) |

## Verification results (from the live run log)

- 98 pinned immutable blob versions downloaded — every repo blob by
  explicit `version_id` (D-16 anchoring; no "latest" pointers)
- `restic check` — **passed on both reconstructed repos** (prod-01, db-01)
- Snapshot restores — both selected snapshots restored to clean trees
- **Baseline verification — 100% exact match on both trees**
- Post-drill: sshfs pull mounts host-visible and serving (app-01 `/pubfiles`,
  db-01 `/dbdumps`), restic-backup/snapshots-cache/worm-copy timers enabled

## Bugs found live (the drill's real value) — all fixed, TDD where applicable

1. **sshfs daemonizing under systemd** (PR #27): rrb-pull@ units reported
   "mounted" then the mount vanished — daemonized sshfs is reaped at cgroup
   cleanup; plus Type=oneshot vs foreground mismatch, and mount-namespace
   sandboxing (ProtectHome/PrivateTmp) hiding mounts from the host where
   restic-backup reads them. Fixed: sshfs `-f` foreground (red test first,
   suite now 168/168), Type=simple, host-namespace mounts.
2. **Third apt-mirror assumption** (PR #27 branch): rebuild-bkup.yml repeated
   the bootstrap/configure bug; same `update_cache: false` fix.
3. **Identity gap chain**: a system-assigned identity dies with its VM — the
   Storage Blob Data Contributor role must be re-granted to the NEW principal,
   mgmt-01's ansible key re-injected, and the new SSH host key verified
   out-of-band. Now scripted end-to-end in the reprovision procedure.

## Honest deviations (recorded)

- M1 (not the named operator) executed the secret-injection step at team
  lead's explicit direction; secrets never transited any terminal recording.
- Vault key generated on mgmt-01 (urandom, 0600, shredded after the drill)
  instead of the runbook's interactive `--ask-vault-pass` — same protection,
  recorded as a deviation driven by remote execution.
- The `stop-all.sh` deallocation proof (the other half of this register row)
  is a separate D5 step, still pending; this drill covers the rebuild half.

## Artifacts

- Prep package: `/home/azureuser/rebuild-prep/` on mgmt-01 (manifest,
  baselines, vault-encrypted inputs; `.vault-pass` shredded post-drill)
