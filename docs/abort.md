# Abort contract (ABORT flag + job gating)

M3 owns `tests/test_abort_helper.py`. M2 owns `tests/test_abort_gate.py` on
`m2-pipeline`. Both are needed for P-5c.

## Mechanism (frozen — software-layer review, R2/R3)

1. **ABORT flag file**: `/srv/agent/ABORT` on the prod host.
   - Presence gates the backup wrapper pre-flight AND between batches.
   - The evaluator on mgmt-01 requests the production marker and a local
     mirror at the same path on bkup-01. M2's wrapper sees the local mirror.
     The SSHFS bridge stays read-only. A production outage cannot suppress
     the request to bkup-01, which is sent first.
   - One batch is one repo/mount pair. Check the marker before the job,
     between pairs and immediately before invoking restic.
2. **mgmt → bkup**: mgmt issues `systemctl stop restic-backup.service` +
   `systemctl mask` on bkup-01 over the already-allowed mgmt→bkup SSH path.
3. **restic atomicity**: an aborted run never lists a snapshot; snapshot count
   is unchanged after a mid-run abort (this is the pass criterion).
4. **Pre-flight > mid-run**: abort-before-start is the primary mechanism;
   SIGTERM mid-run is fallback only.

## Invariants

- No sudoers NOPASSWD anywhere (grep-checked at G3).
- No prod-initiated network flow is ever required for abort.
- Sensor heartbeat loss (or mgmt poll-continuity failure) = fail-safe abort
  with equal weight to a threshold trip.

## Handoff before G3

On 15 December 2026 the app-01 receiver was provisioned with a separate
restricted account and root-owned forced command. Its key authenticated,
an unrelated command was rejected, and a temporary marker was created and
reused in a local fixture. The production marker remained absent. The two
private keys and verified host keys were also staged on mgmt-01.

1. The app-01 receiver uses the restricted `rrb-abort` account. On bkup-01,
   a dedicated root SSH key uses a fixed forced command. Each accepts only the literal SSH request `abort` via the
   fixed [receiver](../services/abort_helper/receive.py). Use separate
   identities from listing and backup pulls, with no interactive shell,
   forwarding or PTY. Pre-provision a protected `/srv/agent` on each host.
   The app user must not be able to modify the marker. Only the backup
   receiver needs the narrowly scoped service-control authorization.
2. The wrapper's `abort_flag` and service condition reference the local
   mirror. On 16 Dec the backup unit was moved from `/etc/systemd/system`
   to `/usr/local/lib/systemd/system`, with a preserved copy at
   `/etc/systemd/system/restic-backup.service.rrb-before-mask`. A
   [runtime mask](https://man7.org/linux/man-pages/man1/systemctl.1.html)
   can be shadowed by a unit under `/etc`. Rebuild procedures must preserve
   the new placement. The receiver checks for both inactive and masked states.
   The runtime mask expires on reboot. The marker remains until reviewed.
   An isolated systemd test confirmed that a unit under `/etc/systemd/system`
   takes precedence over a runtime mask, while the same unit under
   `/usr/lib/systemd/system` reports `masked-runtime`. See
   [test_abort_systemd_layout.py](../tests/test_abort_systemd_layout.py).
   The isolated test itself did not move the live unit.
   The backup identity uses a dedicated SSH key with a fixed
   root-owned receiver command, restricted to mgmt-01 with forwarding and PTY
   disabled by `restrict`. The receiver accepts only the literal `abort`
   request and operates on the fixed backup unit and local marker. See
   [backup-authorized-keys.template](../services/abort_helper/backup-authorized-keys.template).
   It grants the holder of that private key the ability to stop and mask the
   backup service. The key and receiver were installed on bkup-01 after
   explicit approval. An unrelated command was rejected.
3. M3 must add the [two SSH host blocks](../services/abort_helper/ssh_config)
   to the existing mgmt config, preserving the firewall and listing blocks.
   Pin verified public host keys in `/etc/rrb/abort_known_hosts` and provision
   the two systemd credentials named in `evaluator.service`.

The evaluator writes `abort.pending` beside the service alert spool.
An unsuccessful request leaves it for the next poll, including after a
restart. Both endpoints must return success with empty stdout. Repeated
requests preserve existing markers. No automatic release occurs. Check the
service journal for delivery results. An alert alone does not prove abort.

On 16 December 2026 a controlled backup-side request produced a local marker
and an inactive, masked service. A repeated request succeeded with empty
stdout. A subsequent two-host delivery from the mgmt service identity
confirmed both receivers, the app marker and the masked backup unit. Both
repositories had 26 snapshots before and after the delivery. Later on 16 December
2026, a live alert-driven S1 drill (`tools/cryptlock_lite.py --max-files 250`
at `06:37:08Z`) fired `mass-change` at `06:37:21.25Z` (13.1 s), automatically
created `/srv/agent/ABORT` on both `app-01` and `bkup-01`, masked
`restic-backup.service` (`LoadState=masked`, `ActiveState=inactive`), verified
wrapper pre-flight exit code `3`, and kept both `prod-01` and `db-01` at 26
snapshots. The test markers, runtime mask, and temporary script were removed
and `/srv/pubfiles` was restored; `restic-backup.timer` remained active.
A live between-batches abort drill at `07:02:21Z` also verified that dropping
`/srv/agent/ABORT` after batch 1 (`prod-01`) aborted batch 2 (`db-01`) with
`phase=between_batches`, exit code `3`, and `db-01` unchanged at 27 snapshots.

During the coordinated drill verify exit code 3 before any repo writes,
then between batches with no snapshot added to the next repo. Separately
check the snapshot count for a running batch interrupted during the drill
and verify that at least two clean generations remain. Confirm both
receivers and service state before authorizing any recovery or reset.

On 17 December a rebuild left the backup abort receiver and its pinned host
key absent or stale. During a confirmed simulation, mgmt retained the pending
abort and app marker while the backup receiver was unreachable. Backup was
manually stopped and runtime-masked, then the restricted receiver and
out-of-band-verified host pin were restored; the evaluator confirmed both
endpoints. The team confirmed the simulation had ended, and all 321 app and
3 DB baseline files matched before the markers and mask were cleared. A
subsequent backup created new snapshots for both repositories. Rebuild must
also restore and verify this receiver and its host key; the existing rebuild
playbook does not yet provision them automatically.
