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

## Stop everything (fallback for stop-all.sh)

`az vm deallocate -g rrg --name <vm>` for each VM — via portal/CLI only.
NEVER rely on OS-level shutdown (it does not stop billing).
