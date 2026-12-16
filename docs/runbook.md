# Runbook — manual fallback for everything Ansible does

Owner: M6 · Rule: an Ansible failure must never block a gate. If a playbook
breaks, run these steps by hand and file the deviation in the decision log.

## Bootstrap a VM (fallback for bootstrap.yml)

1. `az vm create ... -g rrg --image Ubuntu2404 --size Standard_B2ats_v2 ...`
2. `az vm open-port` / NSG rules per manifest (SSH from known IPs only).
3. `apt-get update && apt-get install -y <packages per runtime_manifest.md>`
4. Copy config files per manifest row; `systemctl daemon-reload && enable --now <units>`.

## Restricted sftp account on prod (fallback for accounts.yml)

1. `useradd -m -s /usr/sbin/nologin sftp-pull`
2. `sshd_config.d/rrb.conf`: `Match User sftp-pull` → `ForceCommand internal-sftp`,
   `ChrootDirectory /srv/sftp`, `PasswordAuthentication no`, `AllowTcpForwarding no`.
3. Bind-mount watched trees under the chroot; authorized_keys entry with
   `restrict,command="internal-sftp"`; root ownership of the tree.

## Reset between rehearsals (fallback for reset.yml)

1. Restore VMs from the checkpoint snapshot (portal/CLI).
2. Re-run failed-step commands per the gate log; verify with the gate's smoke test.

## bkup-death rebuild drill (fallback for rebuild-bkup.yml)

1. Recreate bkup-01 VM (bootstrap).
2. `azcopy copy "<container>/restic/prod-01?<read-SAS>" /srv/restic/prod-01 --recursive`
3. Password from printed escrow → `/etc/restic/prod-01.pwd` (root 0400).
4. `restic -r /srv/restic/prod-01 restore latest --target /tmp/verify`
5. `sha256sum` spot-compare vs the anchored baseline; log to `_meta/logs`.

## Dashboard build, puller and service (M4)

The dashboard binds to loopback. An authenticated access path must be set up
and verified before remote use. TLS alone does not provide MFA.

1. On mgmt-01 install `dash/requirements.txt` into `/opt/rrb-m4/.venv`
   (`flask`, `gunicorn`, `jsonschema`). Node.js is only needed on the build
   host: `cd dash/frontend && npm test && npm run build` refreshes the
   committed compiled assets in `dash/static/`.
2. Copy `services/units/{puller.service,puller.timer,dashboard.service}` to
   `/etc/systemd/system/`, then `systemctl daemon-reload && systemctl
   enable --now puller.timer dashboard.service`.
3. Puller runs as `dashsvc` (member of the `rrb-m3` group for read-only
   spool access), reads `/var/lib/rrb-m3/{alerts,fw,azure}.jsonl`, pulls
   snapshot/restore caches over SFTP from `bkup-01`/`restore-01` (pinned
   host keys, account aliases `rrb-bkup-pull`/`rrb-restore-pull` in
   `/etc/rrb/dash_ssh_config`). Each host uses its own key for `rrb-dash`,
   restricted to source `mgmt-01`, read-only SFTP and a `/var/lib/rrb`
   chroot. Puller validates against `schemas/` and is the single writer of
   `/var/lib/rrb/` on mgmt.
4. Dashboard serves Flask + compiled React on `127.0.0.1:8443` over TLS.
   The current self-signed certificate is for testing and requires browser
   trust setup. An SSH local forward can reach it from an authenticated admin
   host: `ssh -N -L 127.0.0.1:8443:127.0.0.1:8443 rrb-mgmt`. This does
   not itself establish MFA. Configure and verify an MFA-protected access
   path before treating P-4 as complete. Never expose credentials to the UI.
5. Verify with `python3 -m dash.puller` once, then check `/api/state` and the
   four panels (snapshots, change rate, alert MATCH feed, DENIED + restore).

## Timed restore drill (M4, S3)

The restore script selects each blob version at or before the supplied UTC
cutoff, reconstructs the repository, runs `restic check`, and requires two
snapshots plus an explicit snapshot selection. On 2026-12-16 a warm-VM drill
restored snapshot `c14422b81048` from WORM and matched 321/321 baseline
checksums in 4 s from script start (see `evidence/m4-restore-20261216.jsonl`).
Cold-boot time and the final graded drill remain pending.
Snapshot count does not establish that both generations are clean.

Run on the clean, isolated restore VM in `snet-mgmt` (never on prod). Mint a
fresh read-only SAS (`sp=rl`) scoped to `worm-backups` per drill; never store
it in the repo or shell history. Read the short-lived SAS from a root-only
file and remove it after use. Required environment:

```sh
read -r -s RRB_READ_SAS < /etc/rrb/m4-restore-read.sas
export RRB_READ_SAS
RRB_WORM_ACCOUNT=strrbhub RRB_WORM_CONTAINER=worm-backups \
RRB_WORM_PREFIX='<exact repository blob prefix>' \
RRB_RESTORE_CUTOFF='<UTC timestamp after the intended complete backup>' \
RRB_SNAPSHOT_ID='<restic snapshot id>' \
RRB_RESTORE_TARGET=/srv/restore/target \
RRB_BASELINE_MANIFEST=/var/lib/rrb/baselines/app-01.sha256 \
RRB_RESTIC_PASSWORD_FILE=/etc/restic/prod-01.pwd \
bash restore/restore.sh
```

`restore.sh` emits the schema-valid `restore/1` stream to
`/var/lib/rrb/restore/restore-latest.jsonl` (pulled by M4 to mgmt-01) and
fails if SAS scope or expiry is invalid, the cutoff cannot reconstruct a valid
repository with at least two snapshots, the chosen snapshot is missing,
verification is not 100%, or the run exceeds the 30-minute RTO.

## Stop everything (fallback for stop-all.sh)

`az vm deallocate -g rrg --name <vm>` for each VM — via portal/CLI only.
NEVER rely on OS-level shutdown (it does not stop billing).
