# M3 integration on mgmt-01

M3 uses personal SSH for administration of mgmt-01 and app-01. M1 owns
fw-01. Do not use a personal or bootstrap account for the scheduled pulls.

## Read-only inputs

The aliases below belong in `/etc/rrb/ssh_config`
on mgmt-01. Each needs a restricted user, dedicated identity and verified
host key. The remote owner must enforce a fixed command with no shell,
forwarding or PTY. All exporters must return nonzero on failure.

| Owner | SSH alias | Request | Required stdout |
| --- | --- | --- | --- |
| M2 + M3 on app-01 | rrb-app-listing | listing | Complete metadata for /srv/pubfiles using the format below |
| M2 + M3 on db-01 | rrb-db-listing | listing | Complete metadata for /srv/dbdumps using the same format |
| M1 on fw-01 | rrb-fw-journal | journal | Kernel journal JSON lines for the current boot matching the deployed deny prefix, including __CURSOR and _TRANSPORT |

Expected exporter output can be produced with these fixed commands on the
respective hosts. No caller-provided arguments are needed.

```sh
find /srv/pubfiles -type f -printf '%P\0%T@\0%s\0'  # app-01
find /srv/dbdumps -type f -printf '%P\0%T@\0%s\0'   # db-01
journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '
```

## Deployment prerequisites on mgmt-01

Use the units in [services/units](../services/units) with a non-login
`rrb-m3` account and a read-only project checkout at `/opt/rashomon`.
Keep the restricted SSH identities and known-hosts file outside home
directories because the units use ProtectHome. The evaluator and firewall
collector both use `/etc/rrb/ssh_config`.

For the app listing, install [listing-shell](../services/evaluator/listing-shell)
as the fixed shell and forced command for a dedicated `rrb-listing` account.
The shell accepts only the literal request `listing` and returns NUL-delimited
metadata. Restrict the key to mgmt-01, disable forwarding and PTY, and keep
authorized keys root-owned. Install the [listing host block](../services/evaluator/ssh_config),
pin app-01's verified host key, and provision the systemd `app-listing`
credential separately from the firewall and abort keys.

On db-01 install [db-listing-shell](../services/evaluator/db-listing-shell)
as the same fixed shell and forced command for a dedicated `rrb-listing`
account. It is pinned to `/srv/dbdumps` and accepts only `listing`. Grant
only metadata traversal needed by that directory, use a separate DB listing
key restricted to mgmt-01, and pin db-01's verified host key in
`/etc/rrb/db_known_hosts`. Provision the `db-listing` systemd credential and
the `rrb-db-listing` SSH block before restarting the evaluator: a failed DB
listing is a fail-safe abort event. Revalidate both exporters after rebuild.

On 15 December 2026, a dedicated listing account was installed on app-01.
From mgmt-01, two listing pulls as `rrb-m3` returned identical metadata for
321 files. A request for `id` failed. This confirms listing access only.
The mgmt abort keys and pinned host keys were provisioned separately. The
app receiver authenticates with its dedicated key, rejects other requests,
and created a temporary fixture marker twice. No production abort was sent.
On 16 December 2026 the bkup receiver was installed with a separately
restricted root forced-command key. A controlled idle-job test verified
two-host delivery, both markers, inactive and masked backup service, and
unchanged snapshot counts. The test markers and mask were removed after
verification. Mid-run abort and alert-driven G3 remain unverified.

Install the [firewall host block](../services/poller_fwjournald/deploy/ssh_config)
without replacing any existing app listing block. Put the verified public
host key for fw-01 in `/etc/rrb/fw_known_hosts`. Leave the private key at
`/etc/rrb/keys/fwjournal` readable only by root. Systemd passes it to the
firewall unit through LoadCredential. Use the unit for manual pulls too.

The Azure service reads `/etc/rrb/azactivity.env`. Set the container ID and
one Blob log source. The active deployment uses the Log Analytics workspace.

| Variable | Value |
| --- | --- |
| RRB_CONTAINER_ID | Full ARM resource ID ending in `/storageAccounts/strrbhub/blobServices/default/containers/worm-backups` |
| RRB_WORKSPACE_ID | Log Analytics workspace ID (GUID) for StorageBlobLogs |
| RRB_DIAGNOSTIC_ACCOUNT | Alternative diagnostic storage account. Do not set alongside the workspace. |

Grant the VM identity read access to Activity Log and the configured log
destination. The active workspace query uses the past hour of StorageBlobLogs.
The alternative storage mode uses `--auth-mode login`, lists the
StorageDelete, StorageWrite and StorageRead log containers and
reads [hourly Azure resource logs](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/resource-logs)
for the current and previous two UTC hours to catch late arrivals. It warns
for missing categories and fails the poll if all three are absent.
With both Blob settings omitted it warns and only checks management operations.
On 16 December 2026 the workspace collector found one real denied deletion
on two manual pulls without duplication. The Azure timer was enabled and
one scheduled run succeeded. The event was a 403 authorization denial, not
proof of immutability. Azure ingestion latency and the 120-second alert
target remain to be measured.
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

## M3 to M4 dashboard handoff

All three source files below are local to mgmt-01. They are private M3
spools, not dashboard files. M4 owns the puller and its destination tree.

| M3 source | Record | Dashboard destination |
| --- | --- | --- |
| `/var/lib/rrb-m3/alerts.jsonl` | [alert/1](../schemas/alert_record.json) | `/var/lib/rrb/alerts/alerts.jsonl` |
| `/var/lib/rrb-m3/fw.jsonl` | [deny/1](../schemas/deny.json), `source=fw` | `/var/lib/rrb/deny/deny.jsonl` |
| `/var/lib/rrb-m3/azure.jsonl` | deny/1, `source=activity-log` or `storage-blob` | `/var/lib/rrb/deny/deny.jsonl` |

The files are append-only JSONL. They may not exist until their producer
emits its first event. Readers skip incomplete trailing lines. The puller
must validate records against their schemas, combine the two deny sources,
avoid duplicates across repeated reads and remain the single writer of each
destination. Arrange narrowly scoped read access for the puller without
exposing service credentials. Flask reads only the destination tree. Alert
text comes from the policy renderer and is compared with the recorded text
at render time, as specified in the PRD.

The evaluator writes `change-rate/1` records to
`/var/lib/rrb-m3/change-rate.jsonl` after each successful comparison of two
complete listings (normally every 30 seconds). The contract is
[`schemas/change_rate.json`](../schemas/change_rate.json): `ts` is the UTC
observation time, and `file_count` is the number of distinct paths changed in
the preceding 600 seconds, using the same rolling window as the mass-change
alert. The threshold is strictly greater than 200; the graph's reference line
is 200. Repeated changes to one path count once in the window. No sample is
written for the initial baseline or a failed listing. The window starts empty
when the evaluator restarts, so early samples cover only time observed since
that restart. The optional `observed_s` reports seconds of continuous polling
since the baseline or last failed poll, capped at 600; old samples without it
have unknown coverage. A write failure is logged without stopping detection or abort.

The puller validates and ingests this stream, preserving the source spool and
retaining the newest 120 samples in the dashboard cache. The API marks old
data stale independently for each VM; the chart shows app and DB series.
The existing puller service has read access via the `rrb-m3` group. Deploying
this producer and verifying access on the VM are separate steps.

The DB evaluator watches dump files, not the running database's internal data.
The frozen P-5a threshold remains strictly more than 200 distinct files in
10 minutes per tree. A smaller number of encrypted or changed DB dumps will
not trip mass-change; this limitation must not be represented as protection
against every DB ransomware scenario.
In service mode the evaluator also reads the two local deny spools after
processing the listing and any abort request. It appends `fw-drop` alerts
for firewall denials and `blob-delete-attempt` alerts for denied blob or
container deletions. It deduplicates using source and event reference. A
write denial alone is not a deletion attempt, and a denied read alone does
not establish out-of-zone credential use. Those need separate attribution.
The evaluator refuses placeholder alert policy text. A denial record alone
does not establish that the corresponding alert has fired.

## G2 and G3 evidence checklist

The following observations were made on 15 December 2026. Recheck state before
the drill and record timestamps and commit or deployment revisions with the
evidence.

- [x] Firewall collector returned 33 unique rows across repeated pulls on
  mgmt-01. This does not replace a fresh G2 drop and latency measurement.
- [x] Local evaluator fixtures produced a mass-change alert. The 42 M3 tests
  passed after syncing the branch with main.
- [x] In simulated M2 wrapper tests, an abort before the first batch started
  none, and an abort after the app batch prevented the DB batch from starting.
  SSH, systemd and restic were mocked.
- [x] G2: dedicated read-only listing account (`rrb-listing`) and pinned host
  key verified on `app-01` (321 files). On 16 December 2026 (`06:37:08Z`), a
  live S1 drill with `tools/cryptlock_lite.py --max-files 250` (`scp`'d to
  `/tmp`, removed afterward) triggered `mass-change` in
  `/var/lib/rrb-m3/alerts.jsonl` at `06:37:21.25Z` (13.1 s latency, ≤ 120 s,
  verbatim P-5a text). `/etc/hosts` checksum outside `/srv/pubfiles` remained
  unchanged, and all 321 decoy files were restored from backup afterward.
- [x] G2 (firewall): fresh `app-01` → `bkup-01:22` drop triggered at
  `2026-12-16T06:35:13Z` appeared in `/var/lib/rrb-m3/fw.jsonl` at
  `06:35:44Z` (31 s) and emitted verbatim P-5a `fw-drop` in `alerts.jsonl` at
  `06:35:51.65Z` (38.7 s end-to-end, ≤ 120 s).
- [ ] G2 (Azure WORM): genuine 409 immutability deletion denial and Azure
  ingestion latency against the 120 s target remain to be measured (the 16 Dec
  Log Analytics capture verified a 403 authorization denial and `blob-delete-attempt`
  alert conversion, not WORM lock enforcement).
- [x] G3 (alert-driven abort & pre-flight): during the 16 Dec S1 drill,
  `evaluator.service` automatically created `/srv/agent/ABORT` on both `app-01`
  and `bkup-01`, stopped and runtime-masked `restic-backup.service`
  (`LoadState=masked`, `ActiveState=inactive`), verified wrapper pre-flight
  `PREFLIGHT_EXIT=3`, and preserved 26 snapshots on both `prod-01` and `db-01`
  (≥2 clean generations). Zero service-account `NOPASSWD` sudoers entries exist
  on `mgmt-01`, `app-01`, or `bkup-01`. Mid-run abort during an active restic
  write remains to be tested in a coordinated drill with M2.
- [ ] M4: confirm puller access and verify the published alert and deny records
  render under the dashboard account without access to M3 credentials.
# Snapshot content status (E-20)

The backup snapshot cache first checks whether the latest generation contains
regular files. It also restores each new snapshot to temporary storage with
`restic restore --verify`, then compares every file path and SHA-256 with the
team-approved E-08 manifest under `/etc/rrb/baselines/{app-01,db-01}.sha256`.
The check reports matching, missing, changed and extra files, or a verification
error. It reserves disk space and removes the temporary restore afterward.
Results are cached per snapshot and baseline hash; errors are retried.

The dashboard puller transfers `backup-check/1` observations to mgmt; the
evaluator publishes validated, deduplicated `backup-event/1` records, which the
dashboard exposes separately from policy-backed `alert/1` records. This does
not change the frozen policy or send an external notification. A match proves
only that the snapshot matches that baseline; legitimate data changes require a
new reviewed baseline, and restore from WORM still needs its own drill.
Keep the manifests root-owned and update them only after the team verifies and
records the legitimate new state; otherwise a compromised source could be
accepted as the new reference. The event records the exact baseline SHA-256.
