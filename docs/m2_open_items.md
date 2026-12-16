# M2 open items / decisions log (D2 handoff)

This file records ambiguities encountered during M2 local implementation,
the safe default chosen, and who must confirm on gate day. It exists because
I worked autonomously with no ability to ask follow-up questions.

## Must-confirm (top)

1. **Create-only SAS (`sp=c`) vs `azcopy sync` (UNVERIFIED).**
   - Ambiguity: plan says "azcopy sync ... --delete-destination=false" and also "copy identity = create-only SAS (sp=c)". `azcopy sync` may need to enumerate destination (list) which `sp=c` does not grant.
   - Safe default: worm copy uses configurable method, default `copy` with `--overwrite=false` (no destination enumeration). `sync` is available only as explicit config option and is marked UNVERIFIED.
   - Confirm with: M2 owner + M1 (Azure) before D2. Evidence: scratch-container dry run showing which method succeeds with `sp=c`.
   - Files: `services/restic_wrapper/worm_copy.py`, `services/restic_wrapper/deploy/restic-wrapper.conf.example`, `tools/sas_check.sh`.

2. **Azure Storage firewall / network path (bkup-01 outbound to Blob).**
   - ~~Ambiguity: plan states storage firewall allowing only mgmt-01 in some places, but worm copy runs from bkup-01 and manifest allows bkup-01 outbound 443->blob.~~
   - **RESOLVED by M1 (2026-12-15):** storage account `strrbhub` network rules now allow BOTH `snet-mgmt` AND `snet-backup` (cross-subscription VNet rules; Microsoft.Storage service endpoint enabled on both peer subnets). Additionally, **bkup-01 has a managed identity with Storage Blob Data Contributor scoped to strrbhub** — so worm_copy can authenticate as the VM identity (azcopy `--login`-style / OAuth) OR via SAS, whichever the code uses. **Verified from bkup-01 itself: token via IMDS → list containers → HTTP 200.** No config assumption needed anymore; the 443 path is proven.

3. **IP mismatch (docs 10.11.x vs real deployment uses 10.12.x for bkup/mgmt per SSH config).**
   - ~~Ambiguity: docs/manifests show 10.11.x; actual environment may differ.~~
   - **RESOLVED by M1 (2026-12-15):** authoritative addresses (D-11 split topology):
     fw-01 10.11.99.5 · app-01 10.11.10.5 · db-01 10.11.20.5 · **bkup-01 10.12.30.5** · **mgmt-01 10.12.90.5** · restore-01 10.12.90.10. Hub sub = e47e2951 (rrg), peer sub = 39677d40 (rrg-peer). M2's no-hardcoding choice stands — endpoints via config/env; use these values when filling `restic-wrapper.conf` on real hosts. `docs/runtime_manifest.md` on main is the maintained source of truth for addresses.

## Defaults applied

4. **ABORT flag path/writer ambiguity (abort.md vs read-only mount).**
   - Ambiguity: `docs/abort.md` says flag is on prod host and "checked by the wrapper on bkup-01's side of the bridge" but pull is read-only/chrooted.
   - Safe default: `abort_flag` path is configurable (`/srv/agent/ABORT` default). Wrapper treats flag as present only when the path exists. With default `abort_strict=false`, an unreadable path does NOT abort (avoids false-positive aborts). `abort_strict=true` makes unreadable-path abort.
   - Who writes the flag: NOT DECIDED by M2. Must be confirmed (mgmt-side marker visible to bkup, or a local bkup path controlled by mgmt stop/mask flow).
   - Confirm with: M3 (evaluator/abort authority) + M2.

5. **"Batch" definition / mid-run abort semantics.**
   - Ambiguity: "between batches" not concretely defined.
   - Safe default: batch = one repo/mount pair (`batches[]` entry). Wrapper checks ABORT preflight, before each batch, and immediately before invoking restic. If ABORT appears after a batch completes, next batch is not started. A started restic backup is terminated on SIGTERM (best effort) and the wrapper exits non-zero; test asserts snapshot count unchanged for the not-started batch.
   - Confirm with: M3.

6. **snap/1 schema requires `generations >= 2` but real state may be <2.**
   - Ambiguity: schema/contract tension.
   - Safe default: producer publishes honest `generations` count and sets `ok=false` with error when <2. It does NOT lie to satisfy schema minimum. Schema remains unchanged (M2 not allowed).
   - Confirm with: M4/M5 (schema owner) and M2.

7. **Script name sas_check.sh vs sas_check.py.**
   - Safe default: `tools/sas_check.sh` (matches issue). Python not used.

8. **T-P2-worm / T-P3-leastpriv format.**
   - Safe default: gate-day shell scripts under `tests/gate/` (red stubs now). Pytest covers local logic with stubs (`tests/test_sas_check.py`).

9. **restic-backup.service user.**
   - Safe default: `root` with strong systemd hardening because `/etc/restic/*.pwd` is root:0400.
   - Alternative (not implemented): `DynamicUser`/`LoadCredential` + ACLs; confirm with M1/M2.

10. **Timer cadence.**
   - Safe default: restic-backup hourly (`OnCalendar=hourly`), snapshots-cache every 60s. Both manually triggerable.

11. **DB type unknown (PRD Q-1).**
   - Safe default: `tools/generate_db_dump.sh` supports `RRB_DUMP_CMD`; default writes deterministic synthetic SQL dump.

12. **WORM copy ABORT + restic check ordering.**
   - Safe default: ABORT checked before job and before each repo; `restic check` runs before any upload for that repo.

13. **Evidence IDs.**
   - Safe default: no E-xx invented; suggested commits use `[E-??]`.

## DOCX-vs-repo conflicts found

14. **DOCX says "azcopy sync" for WORM copy; issue/manifest implies create-only SAS.**
   - Chose safe default #1 (copy default, sync optional/UNVERIFIED).

15. **Manifest says snapshots-cache.timer only; plan text mentions snapshots-cache root timer.**
   - Implemented as service+timer pair (matches systemd practice).

16. **`lib/wire.py` is a stub (NotImplementedError) but contracts mention it.**
   - `snapshots_cache.py` implements atomic publish locally (tmp+fsync+rename) to avoid depending on stub. Can be switched to `lib.wire.atomic_publish` once M3 implements it.
   - Confirm with: M3.

17. **Existing tests import pytest but pytest is not installed in this environment.**
   - Local verification used a minimal unittest runner; tests themselves are pytest-compatible. CI/devbox should install pytest.
   - Confirm with: team.

## Person confirmation map

- M1 (infra/firewall): items 2,3,9, storage firewall, IP plan.
- M2 (pipeline owner): items 1,4,5,10,12.
- M3 (abort/evaluator): items 4,5.
- M4/M5 (dashboard/schema/evidence): items 6,13,16,17.

## Live D2 findings (2026-12-15, bkup-01/app-01/db-01)

Recorded after the hosts were brought up; no secrets included.

1. **snapshots-cache needed `--no-lock`.** The cache unit mounts
   `/srv/restic` read-only (`ProtectSystem=strict` + `ReadOnlyPaths`), so
   `restic snapshots` failed creating a lock. Producer now passes
   `--no-lock`; test added in `tests/test_snapshots_schema.py`. Cache
   publishes 3 generations for both repos.
2. **Persistent pull mounts.** Manual `mounts mount` calls did not survive
   the SSH session, so `rrb-pull@.service` was added (instance env files
   `/etc/rrb/pull/<vm>.env`, no IPs in the unit). `restic-backup.service`
   Wants/After both instances. Instances enabled at boot.
3. **bkup-01 actual address is 10.12.30.5**, while this repo still shows
   10.11.30.5 in runtime_manifest/docs. Not changed here: needs M1/M2
   confirmation to avoid contradicting the DOCX topology.
4. **restore VM unreachable from the bastion** (`No route to host`), which
   matches the manifest ("deallocated between drills"). Restic/azcopy pin
   on restore VM therefore still unverified.
5. **No Azure login on mgmt-01** (`az account show` asks for `az login`),
   so scratch-container WORM validation (D2 step 1) and the SAS dry-run
   are still blocked on operator credentials.
6. Live abort gate verified: flag present => wrapper exits 3 preflight and
   the unit is skipped by `ConditionPathExists`; flag removed afterwards.
7. `prod->bkup` TCP 22/443 from app-01 and db-01 times out (P-1 evidence);
   both prod hosts listen on 22 only (plus loopback resolver stubs).

## Live D3 update (2026-12-16, bkup-01)

1. **WORM copy live via Managed Identity (D-18).** `worm_copy.py` now supports
   `auth_mode: "msi"` (`AZCOPY_AUTO_LOGIN_TYPE=MSI`, `AZCOPY_JOB_PLAN_LOCATION=/tmp/azcopy`)
   and `worm.container_url` in `/etc/rrb/restic-wrapper.conf` while keeping SAS mode intact.
   `worm-copy.timer` is enabled and active; live runs passed `restic check` for both
   `prod-01` and `db-01` and uploaded 80 blobs (including `_meta/logs/*.json`) to
   `strrbhub/worm-backups`.
2. **Live between-batches abort verified (P-5c / E-12).** Triggering `/srv/agent/ABORT`
   during a backup run (`07:02:21Z`) completed `prod-01` (`f00dac2e`) and aborted before
   `db-01` (`phase=between_batches`, `rc=3`, `db-01` unchanged at 27 snapshots).
3. **Remaining M2 gate item:** witnessed WORM lock ceremony on `worm-backups` (requires
   M1 ARM control-plane permission + M5 witness per D-07/D-16).

