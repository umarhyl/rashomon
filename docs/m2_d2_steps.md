# M2 D2/D3 gate-day runbook (draft, local-prepared)

This is the M2 execution runbook for live infrastructure. It is written to be
safe-by-default: no destructive commands are run automatically, secrets are not
printed, and worm-backups is never touched before the lock is confirmed.

## Global safety rules

- Never print or commit secrets (`*.pwd`, SAS, keys). Use env vars or root-only files.
- Do not run real commands against `worm-backups` until immutability is LOCKED and witnessed.
- Use a scratch container first (UNLOCKED, minimal retention) for WORM behavior tests.
- Keep a second admin SSH session open before any sshd reload.
- Nothing in scripts hardcodes IPs; pass hosts via config/SSH config.

## D2 - Deploy & wire (host-by-host)

### Step 0 - Preflight (operator laptop)
- Command: `git status` and confirm only M2 files changed.
- Command: `python3 -m compileall -q lib services tools tests` (or local equivalent)
- Command: run pytest in project venv (`python3 -m pytest tests/ -v`).
- Expected: tests pass (except unrelated env issues documented).
- Evidence: terminal log saved as `[E-??]`.
- Failure: fix locally before touching hosts.

### Step 1 - Scratch container WORM validation (Azure, scratch only)
- Command (Portal/ARM): create container `scratch-worm-test` (or name from config) with version-level immutability ENABLED, **UNLOCKED**, minimal retention (e.g. 1 day) for validation.
- Command: generate create-only SAS for scratch (`sp=c`, `sr=c`, short expiry) and store in env `RRB_WORM_SAS` (do not echo).
- Command: `RRB_WORM_SAS=... RRB_WORM_CONTAINER_URL='https://<acct>.blob.core.windows.net/<scratch>' ./tools/sas_check.sh check-sas --sas-env RRB_WORM_SAS --max-ttl-seconds 3600`
- Expected: `OK: create-only container SAS...`
- Command: `RRB_WORM_SAS=... RRB_WORM_CONTAINER_URL='https://<acct>.blob.core.windows.net/<scratch>' ./tools/sas_check.sh dry-run --container-url-env RRB_WORM_CONTAINER_URL --sas-env RRB_WORM_SAS --method copy --azcopy-bin azcopy`
- Expected: dry-run completes; method reported. If it fails, record as SAS/permission finding.
- Evidence: command output (redacted), container policy screenshot.
- Failure: do NOT proceed to real container; resolve SAS permissions/method.

### Step 2 - app-01/db-01 restricted pull accounts (P-1/P-3)
- Command (RUN ON app-01/db-01, root): `./services/restic_wrapper/deploy/setup_sftp_pull.sh --source-dir /srv/pubfiles --authorized-keys-file /root/sftp-pull.authorized_keys`
- For db-01 use watched dumps dir (`--source-dir <dumps-dir>`).
- Expected: `sshd config OK; ... done`. sftp-pull has no shell, chroot bind mount is read-only.
- Evidence: `sshd -T | grep -i forcecommand` excerpt, `mount | grep /srv/sftp`, account line from `/etc/passwd`.
- Failure: restore previous sshd config from backup; do not reload broken config.

### Step 3 - bkup-01 mounts (read-only sshfs)
- Command (RUN ON bkup-01, root): install packages `openssh-client sshfs fuse3 restic azcopy`.
- Command: place config at `/etc/rrb/restic-wrapper.conf` (from example, real paths/hosts).
- Command: `python3 -m services.restic_wrapper.mounts mount --remote 'sftp-pull@<app-host>:/pubfiles' --mount-point /mnt/pull/app-01 --identity-file /etc/rrb/keys/sftp_pull_ed25519`
- Command: `mountpoint -q /mnt/pull/app-01 && echo OK`
- Expected: `OK`. Repeat for db-01.
- Evidence: `findmnt`/`mount` line showing `ro`.
- Failure: unmount, fix key/chroot, retry.

### Step 4 - bkup-01 repos + 2 generations
- Command (RUN ON bkup-01, root): `./services/restic_wrapper/deploy/setup_bkup01.sh --config /etc/rrb/restic-wrapper.conf --print-escrow`
- Expected: repos initialized, password files created only if absent, timers enabled.
- Command (manual trigger #1): `systemctl start restic-backup.service` then `restic -r /srv/restic/prod-01 --password-file /etc/restic/prod-01.pwd snapshots --json`
- Command (manual trigger #2): create/change fixture data then start service again; verify snapshots count >=2.
- Evidence: snapshot JSON showing >=2 generations for each repo.
- Failure: check mountpoint, ABORT flag absent, service journal.

### Step 5 - Decoy / dump / baseline (Act 0)
- Command (app-01): `python3 tools/generate_decoy_tree.py --root /srv/pubfiles --count 320 --seed 1`
- Command (db-01): `RRB_DUMP_CMD='<real dump cmd>' ./tools/generate_db_dump.sh --out-dir <dumps-dir>` (or omit RRB_DUMP_CMD for synthetic).
- Command (bkup-01, after pull/mount): `python3 tools/baseline_manifest.py generate --root /mnt/pull/app-01 --out /var/lib/rrb/baselines/app-01.sha256`
- Expected: manifest generated; stored off-machine (and later anchored as planned).
- Evidence: manifest hash, file counts.

### Step 6 - LOCK worm-backups (human step, IRREVERSIBLE)
- Action (Portal/ARM, human with @queenta-wijaya witnessing): create/confirm `worm-backups` container with version-level immutability, 30-day retention, then LOCK policy.
- IRREVERSIBLE: after lock, retention cannot be shortened/removed. Do not lock wrong container/scope.
- **NO upload to worm-backups before lock is confirmed.**
- Evidence: screenshot/ARM export showing Locked policy, witness note in evidence register.

### Step 7 - First real copy to worm-backups (after lock only)
- Command: set `worm.enabled=true`, `method=copy` in config; set SAS env/file (create-only, short TTL).
- Command: `systemctl start worm-copy.service`
- Expected: restic check passes, upload succeeds, meta log written under `_meta/logs/`.
- Evidence: service journal, blob listing metadata (if separate read identity exists), local meta JSON.
- Failure: if copy fails due `sp=c` permission, record and evaluate alternative (see open items) WITHOUT weakening P-2/P-3.

### Step 8 - Gate checks
- Run `tests/gate/T-P1-pull-only.sh` with `RRB_GATE_READY=yes` on named hosts.
- Run `tests/gate/T-P2-worm.sh` only on scratch unless real locked checks are explicitly approved (`RRB_ALLOW_REAL=yes RRB_WORM_LOCKED=yes`).
- Run `tests/gate/T-P3-leastpriv.sh` with SAS env set.
- Evidence: outputs captured as `[E-??]`.

## D3 support tasks

- Verify >=2 generations after S1/S2 with `restic snapshots --json` for each repo.
- Support S4 by confirming pull account cannot shell/forward and prod cannot push to bkup.
- Ensure ABORT flag semantics are exercised (wrapper preflight/between-batches).

## D4-D5 support tasks

- Support S3 restore drill: restore from locked copy to isolated restore VM using fresh read SAS (`sp=rl`) per policy (restore identity separate from copy identity).
- If RTO nears 30 min, shrink decoy dataset size (configurable generator count) before demo; document change.
- Fill bkup-01 rows in `docs/runtime_manifest.md` with exact observed package versions after deploy.

## Evidence checklist (suggested IDs, do not commit as real IDs)

- [E-??] scratch WORM validation (upload/overwrite/delete behavior)
- [E-??] sftp-pull account restriction proof
- [E-??] sshfs read-only mount proof
- [E-??] restic snapshots >=2 generations
- [E-??] worm-backups lock confirmation
- [E-??] first real copy + meta log
- [E-??] T-P1/T-P2/T-P3 outputs

## M1 update (2026-12-15): storage path OPEN for bkup-01

The blob network path is verified working — do not treat it as an
assumption anymore:

- `strrbhub` firewall allows snet-backup (VNet rule + service endpoint, alongside snet-mgmt)
- bkup-01 has a managed identity: Storage Blob Data Contributor scoped to strrbhub
- Verified from bkup-01: IMDS token → `GET /?restype=container&comp=list` → **HTTP 200** (with `x-ms-version: 2023-11-03` header; older default versions reject Bearer auth)

Practical notes for the copy job:
- azcopy honors managed identity via OAuth; if you use raw REST instead, include `x-ms-version: 2023-11-03` — Bearer auth is rejected on older API versions (that cost 20 minutes to find).
- SAS path (sp=c, container-scoped) remains supported for the sas_check gate test — ask M1 to mint it when you reach that step.
- Restore read-SAS (sp=rl) is minted per-drill by M1, not stored.
