# Runbook — manual fallback for everything Ansible does

Owner: M6 · Rule: an Ansible failure must never block a gate. If a playbook
breaks, run these steps by hand and file the deviation in the decision log.

## D0: Install Ansible on mgmt-01

Ansible is agentless: run the controller on `mgmt-01` and connect to managed
VMs over SSH port 22 as `azureuser`. Do not add a listener, copy credentials
into the repository, or use Ansible to run live demo Acts 1–4.

1. Connect to `mgmt-01` and install the distro package:
   `sudo apt-get update && sudo apt-get install -y ansible-core`.
2. Verify with `ansible --version`. Keep the existing SSH private key on
   `mgmt-01` with owner-only permissions and ensure the managed hosts' verified
   host keys are in `~/.ssh/known_hosts`; do not disable host-key checking.
3. From the project checkout, run `cd ansible` and check connectivity with
   `ansible prod:backup:mgmt -m ping`. The inventory uses `azureuser`; ensure
   the account has the required sudo authorization. Add `--ask-become-pass`
   to playbook commands if sudo requires a password; never store that password
   in the inventory or repository.
4. Validate and dry-run with
   `ansible-playbook --syntax-check playbooks/bootstrap.yml` and
   `ansible-playbook --check --diff playbooks/bootstrap.yml`. Add
   `--ask-become-pass` to the dry-run command when required by sudo policy.

The committed `ansible/ansible.cfg` enforces known-host checking, noninteractive
SSH, and a 10-second connection timeout. Keep `ansible.cfg` and the inventory
in the `ansible/` directory when running these commands. The `fw-01` host is
listed for reference but remains M1-only; `restore-01` is ephemeral and is
not part of the default bootstrap target.

## D1: Bootstrap a VM (fallback for bootstrap.yml)

For each of `app-01`, `db-01`, `bkup-01`, and `mgmt-01`, connect from
`mgmt-01` over the existing SSH path and perform:

1. `sudo apt-get update && sudo apt-get install -y ca-certificates openssh-client openssh-server`.
2. Install `/etc/ssh/sshd_config.d/00-rrb-hardening.conf` as root, mode `0644`,
   with `PermitRootLogin no`, `PasswordAuthentication no`,
   `KbdInteractiveAuthentication no`, `PermitEmptyPasswords no`,
   `PubkeyAuthentication yes`, `MaxAuthTries 4`, and `LoginGraceTime 30`.
3. Run `sudo sshd -t`. Only if it succeeds, run `sudo systemctl reload ssh`;
   retain the current session and verify a second SSH connection before closing it.
4. On `mgmt-01` only, install Chrony and configure
   `/etc/chrony/chrony.conf` with `server 168.63.129.16 iburst minpoll 4 maxpoll 10`,
   `driftfile /var/lib/chrony/chrony.drift`, `makestep 1 3`, `rtcsync`,
   `port 0`, and `cmdport 0`; then run
   `sudo systemctl enable --now chrony` and verify `chronyc tracking`.
   Production hosts do not initiate NTP traffic; `mgmt-01` is the project clock
   authority (PRD N-01/N-03).

Use the package/configuration versions and systemd units in
`docs/runtime_manifest.md` for later role-specific deployment. Do not change
the firewall or add ports as part of bootstrap.

## D2: Configure SFTP, restic, and systemd

The configuration playbook targets `app-01`, `db-01`, and `bkup-01`; it does
not target `fw-01`, and it never runs the live demo acts. Run it from
`mgmt-01` in `ansible/`, after verifying the SSH host keys:

1. Set `RRB_DB_DUMPS_DIR` to the actual absolute watched dump directory on
   `db-01`. Put verified app/db SSH host-key lines (keyed by their private IPs)
   in `/etc/rrb/prod_known_hosts` on `mgmt-01` and export the file contents as
   `RRB_PROD_SSH_KNOWN_HOSTS`. Do not trust unverified `ssh-keyscan` output.
2. From `mgmt-01`'s `ansible/` directory, run
   `ansible-playbook --syntax-check playbooks/configure.yml`, then
   `ansible-playbook --check --diff playbooks/configure.yml`.
3. Apply with `ansible-playbook playbooks/configure.yml`. The playbook creates
   the SFTP private key only on `bkup-01`, installs its public half as a
   forced read-only SFTP key on the production hosts, binds each watched tree
   read-only under `/srv/sftp`, and requires strict SSH host-key checking for
   the pull mounts.
4. It installs the pinned restic/sshfs/fuse3 packages, checksum-pinned AzCopy,
   wrapper configuration (only if absent), existing wrapper code, pull
   environment files and systemd units. Restic passwords are generated only
   when missing; the helper does not print their contents.
5. Transfer each `/etc/restic/*.pwd` password to the team's approved encrypted,
   offline escrow. Verify the escrow receipt. Do not copy passwords into Git,
   command-line arguments, terminal recordings, or evidence logs. The
   `worm-copy.timer` remains disabled until a human confirms that the
   production 30-day immutability policy is Locked.
6. To create the first restic generation, first check both read-only mounts
   and confirm `/srv/agent/ABORT` is absent, then run
   `sudo systemctl start restic-backup.service` once on `bkup-01`. Verify
   `restic snapshots --json` for both repositories. This one-shot backup is
   deliberately not part of the idempotent configuration playbook. No
   `forget` or `prune` operation is permitted during the demo window.

The matching manual fallback is to install the pinned packages from
`docs/runtime_manifest.md`, generate the pull key on `bkup-01`, install the
public-key forced-command entry and `sshd_rrb.conf` on each production host,
bind-mount each watched tree read-only and add the matching `bind,ro` entry to
`/etc/fstab`. Run `sshd -t` before reloading `ssh`. On `bkup-01`, install the
files in `services/restic_wrapper/units/` at the paths used by
`configure.yml`, create `/etc/rrb/pull/{app-01,db-01}.env` from the deployed
private IPs and actual DB dump path, run
`setup_bkup01.sh --config /etc/rrb/restic-wrapper.conf`, then reload systemd
and enable `rrb-pull@app-01`, `rrb-pull@db-01`, `restic-backup.timer`, and
`snapshots-cache.timer`. Check both mounts with `mountpoint -q` before
triggering a backup.

## D2: First VM snapshot checkpoint

This is a one-time Azure control-plane operation, separate from the SSH-only
Ansible playbooks. From `mgmt-01`, authenticate with its authorized Azure
identity (`az login --identity`) and check access to both subscriptions. Use
the deterministic name to avoid creating duplicate checkpoints:

```bash
set -euo pipefail
snapshot_os_disk() {
  local subscription="$1" rg="$2" vm="$3" name="${3}-g1-checkpoint" disk existing
  existing=$(az snapshot list --subscription "$subscription" --resource-group "$rg" \
    --query "[?name=='$name'].name | [0]" -o tsv)
  if [[ -n "$existing" ]]; then
    echo "already exists: $name"
    return
  fi
  disk=$(az vm show --subscription "$subscription" --resource-group "$rg" --name "$vm" \
    --query storageProfile.osDisk.name -o tsv)
  az snapshot create --subscription "$subscription" --resource-group "$rg" \
    --name "$name" --source "$disk" --only-show-errors
}

HUB=e47e2951-e971-4c5e-b4f9-a462b1ec79cf
PEER=39677d40-b6b8-4615-8a3e-bed00af30cfc
for vm in fw-01 app-01 db-01; do snapshot_os_disk "$HUB" rrg "$vm"; done
for vm in bkup-01 mgmt-01; do snapshot_os_disk "$PEER" rrg-peer "$vm"; done
```

Verify each snapshot reaches `provisioningState=Succeeded` with
`az snapshot show`. Save the command output and snapshot IDs as checkpoint
evidence; do not mistake a restic repository generation for an Azure VM disk
checkpoint.

## D3/D5: Reset between rehearsals

Capture and review all run logs before reset. A reset is gated because it
removes ABORT markers; it does not delete restic history, WORM blobs, evidence,
VM configuration, or production data.

```bash
cd ansible
ansible-playbook --syntax-check playbooks/reset-rehearsal.yml
ansible-playbook --check playbooks/reset-rehearsal.yml \
  -e rrb_reset_approved=true -e rrb_reset_evidence_reviewed=true
ansible-playbook playbooks/reset-rehearsal.yml \
  -e rrb_reset_approved=true -e rrb_reset_evidence_reviewed=true
```

The playbook refuses to proceed if `restic-backup.service` is active. Its
manual fallback is to check that service is inactive, remove only the reviewed
`/srv/agent/ABORT` markers on prod and bkup, run
`systemctl unmask --runtime restic-backup.service` on bkup if the abort
receiver created a runtime mask, and remove only
`/var/tmp/rrb-rebuild-verify` and `/var/tmp/rrb-rebuild`. Preserve the logs
and evidence outside those temporary directories before cleanup.

## D3/D4: bkup-death rebuild drill

`rebuild-bkup.yml` assumes a newly provisioned, SSH-reachable `bkup-01`; it
does not create/delete Azure VMs. Re-provision the VM through the approved
Azure procedure, verify its SSH host-key fingerprint out-of-band, and update
`mgmt-01`'s known-host entry only after verification. The playbook fails
closed unless the inputs below are available:

- An external variable file owned by the Ansible operator on `mgmt-01`, mode
  `0600`, encrypted with Ansible Vault. It contains
  `rrb_rebuild_approved: true`, `rrb_worm_lock_confirmed: true` only after a
  human verifies the container is Locked, the WORM container URL without SAS,
  the two escrowed restic passwords, and the two selected 64-hex restic
  snapshot IDs. Keep the Vault password separate/offline and enter it at the
  prompt; do not put it on the command line.
- `rrb_blob_versions`: one `{name, version_id}` entry for every repo blob in
  both `prod-01/` and `db-01/`. Select and anchor the immutable version IDs
  under D-16; the playbook uses AzCopy `--list-of-versions` and never falls
  back to mutable current-version pointers.
- Absolute paths on `mgmt-01` to the off-machine app and DB checksum baseline
  manifests. The existing E-08 note says its baseline was on bkup-01; obtain
  and verify independent copies before destroying/replacing that VM.

Prepare the protected input file with entries shaped like
`{name: "prod-01/config", version_id: "<selected-version-id>"}`; include every
blob from both repositories and replace the example values with the audited
version inventory. Encrypt the file with `ansible-vault encrypt`. From
`mgmt-01` in the `ansible/` directory, validate with
`ansible-playbook --syntax-check playbooks/rebuild-bkup.yml`, then run a
dry-run using the protected input file:
`ansible-playbook --check --ask-vault-pass playbooks/rebuild-bkup.yml -e @/path/to/rebuild-inputs.yml`.
The live command is
`ansible-playbook --ask-vault-pass playbooks/rebuild-bkup.yml -e @/path/to/rebuild-inputs.yml`.
Passwords are never printed by the playbook. It checksum-pins AzCopy, restores
each explicitly selected Blob version to its repository path using bkup's
managed identity, runs `restic check`, restores the selected snapshots, and
requires exact baseline matches (no missing, changed, or extra files) under
the restored watched-tree paths `/mnt/pull/app-01` and `/mnt/pull/db-01`.
Existing repositories are not deleted or overwritten; a partial download
requires a fresh bkup host before retrying.

Manual fallback: install the pinned restic and AzCopy releases, create
root-only `/etc/restic/*.pwd` files from the verified escrow and copy the
anchored baselines from mgmt-01. For every entry in the reviewed version
manifest, write its version ID to a temporary file and run
`azcopy copy "<container>/<blob-name>" <temporary-directory>
--list-of-versions=<version-id-file>` with managed-identity auth. Move the
version-named download to its original `/srv/restic/<repo>/<blob-path>`,
then run `restic -r <repo> --password-file <password-file> check` and restore
the selected snapshot ID to a new empty directory. Verify the complete tree
with `python3 tools/baseline_manifest.py verify --root <target>/mnt/pull/<vm>
--manifest <anchored-baseline>`; do not use `latest` or spot-check hashes.

Record UTC start/end times, selected Blob version manifest hash, snapshot IDs,
restic checks, exact checksum counts, RTO, and redacted output in
`evidence/E-17-bkup-rebuild-drill.md`. This file is a template, not proof;
register the completed artifact in `evidence/E-REGISTER.md` with `P-6` and the
actual evidence commit hash only after the drill passes. A passing drill must
finish within 30 minutes.

## D1/D6: Stop everything and close the ledger

Before deallocation, preview `./ops/stop-all.sh --dry-run`. Then run
`./ops/stop-all.sh`; it deallocates `fw-01`, `app-01`, `db-01` in hub
subscription `e47e2951-e971-4c5e-b4f9-a462b1ec79cf` / `rrg`, plus
`bkup-01`, `mgmt-01`, and a provisioned `restore-01` in peer subscription
`39677d40-b6b8-4615-8a3e-bed00af30cfc` / `rrg-peer`. Check each VM with
`az vm list --show-details` in its subscription. Missing optional `restore-01`
is skipped; a missing required VM or API failure is reported as an error.
Never use OS shutdown as a billing control.

At the end of each UTC day, reconcile VM hours and charges from Azure Cost
Management into `ops/cost-ledger.csv`. Keep unknown values blank and clearly
mark the close pending; never substitute zero for unknown cost. After the final
rehearsal, verify all present VMs are deallocated and close the final ledger
row with measured data.
