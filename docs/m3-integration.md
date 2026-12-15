# M3 integration on mgmt-01

M3 uses personal SSH for administration of mgmt-01 and app-01. M1 owns
fw-01. Do not use a personal or bootstrap account for the scheduled pulls.

## Read-only inputs

The two alias names below belong in `/etc/rrb/ssh_config`
on mgmt-01. Each needs a restricted user, dedicated identity and verified
host key. The remote owner must enforce a fixed command with no shell,
forwarding or PTY. Both exporters must return nonzero on failure.

| Owner | SSH alias | Request | Required stdout |
| --- | --- | --- | --- |
| M2 + M3 on app-01 | rrb-app-listing | listing | Complete metadata for /srv/pubfiles using the format below |
| M1 on fw-01 | rrb-fw-journal | journal | Kernel journal JSON lines for the current boot matching the deployed deny prefix, including __CURSOR and _TRANSPORT |

Expected exporter output can be produced with these fixed commands on the
respective hosts. No caller-provided arguments are needed.

```sh
find /srv/pubfiles -type f -printf '%P\0%T@\0%s\0'
journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '
```

## Deployment prerequisites on mgmt-01

Use the units in [services/units](../services/units) with a non-login
`rrb-m3` account and a read-only project checkout at `/opt/rashomon`.
Keep the restricted SSH identities and known-hosts file outside home
directories because the units use ProtectHome. The evaluator and firewall
collector both use `/etc/rrb/ssh_config`.

Install the [firewall host block](../services/poller_fwjournald/deploy/ssh_config)
without replacing any existing app listing block. Put the verified public
host key for fw-01 in `/etc/rrb/fw_known_hosts`. Leave the private key at
`/etc/rrb/keys/fwjournal` readable only by root. Systemd passes it to the
firewall unit through LoadCredential. Use the unit for manual pulls too.

The Azure service reads `/etc/rrb/azactivity.env`. Set the container ID and
one Blob log source. The M1 deployment uses the diagnostic storage account.

| Variable | Value |
| --- | --- |
| RRB_CONTAINER_ID | Full ARM resource ID ending in `/storageAccounts/strrbhub/blobServices/default/containers/worm-backups` |
| RRB_DIAGNOSTIC_ACCOUNT | `strrbdiag` for the `bloblogs` diagnostic setting on strrbhub |
| RRB_WORKSPACE_ID | Alternative Log Analytics workspace ID (GUID) for StorageBlobLogs |

Grant the VM identity read access to Activity Log and list/read access to
the log destination. Storage reads use `--auth-mode login`. The collector
lists the StorageDelete, StorageWrite and StorageRead log containers and
reads [hourly Azure resource logs](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/resource-logs)
for the current and previous two UTC hours to catch late arrivals. It warns
for missing categories and fails the poll if all three are absent.
With both Blob settings omitted it warns and only checks management operations.
The unit signs in with the VM managed
identity per run and systemd removes the private CLI context from
`/run/rrb-azactivity` on exit.

## Manual checks

Use the frozen policy files and `tools/policy_sync.py` from the same M5
revision. The 15 Dec deployment used M5 commit `f033d50`. Run from the
project root on mgmt-01 after installing the units and before enabling timers.

```sh
sudo -u rrb-m3 python3 -B -m tools.policy_sync --check
systemd-analyze verify services/units/*.service services/units/*.timer
sudo systemctl start poller-fwjournald.service
sudo systemctl start poller-azactivity.service
systemctl show -p Result -p ExecMainStatus poller-fwjournald.service poller-azactivity.service
```

Verify the dedicated `rrb-app-listing` account and complete the
[abort handoff](abort.md#handoff-before-g3) before starting the evaluator.
The first successful listing establishes a baseline. Service mode requests
containment on mass change or poll loss, including a failed first pull.
The foreground command without an output path only prints alerts.
Do not count a fixture run as live evidence.

The firewall collector runs once and deduplicates by journal cursor in its
own spool. M4's puller owns the dashboard files. For G2 verify a fresh
real drop and check that repeating the pull adds no duplicate row.

Before enabling the Azure timer, check `journalctl -u poller-azactivity.service`
for missing categories. Confirm a known WORM denial by request ID in
`/var/lib/rrb-m3/azure.jsonl` and repeat the pull. The same ID should occur
once with card S2 and the expected destination. An empty spool or a successful
Activity Log query alone does not verify Blob delivery.

## Activation after the checks pass

Install the five unit files under `/etc/systemd/system/`. Start only the
units whose inputs have been verified. Avoid simultaneous manual and
scheduled writes to the same file.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now evaluator.service
sudo systemctl enable --now poller-fwjournald.timer
sudo systemctl enable --now poller-azactivity.timer
systemctl status evaluator.service poller-fwjournald.timer poller-azactivity.timer
```

Systemd creates `/var/lib/rrb-m3/` for the private spools. For manual checks
before activation, prepare that directory with owner `rrb-m3` and mode 0750.
The evaluator writes `alerts.jsonl` and refuses draft placeholder text.
The two timers request runs every 30 seconds. The Azure poller queries one hour
of Activity Log, deduplicates overlapping results, and reports a failed run if
either source fails. Check service logs as well as timer state. For G2
verify a real denial from each source and measure end-to-end latency.
The dashboard puller still needs to ingest the separate spools.
