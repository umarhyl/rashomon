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
private keys and verified host keys were also staged on mgmt-01. The bkup-01
receiver is not provisioned and no end-to-end abort has been attempted.

1. M2 and M3 must provision the restricted `rrb-abort` receiver on bkup-01
   and verify the existing app-01 receiver. Each accepts only the literal SSH request `abort` via the
   fixed [receiver](../services/abort_helper/receive.py). Use separate
   identities from listing and backup pulls, with no interactive shell,
   forwarding or PTY. Pre-provision a protected `/srv/agent` on each host.
   The app user must not be able to modify the marker. Only the backup
   receiver needs the narrowly scoped service-control authorization.
2. M2 must verify the wrapper's `abort_flag` and the service condition
   both reference the local mirror. The deployed unit was in
   `/etc/systemd/system` on 15 Dec. A [runtime mask](https://man7.org/linux/man-pages/man1/systemctl.1.html)
   can be shadowed by a unit there. Resolve the unit placement with M2
   before G3. The receiver checks for both inactive and masked states.
   The runtime mask expires on reboot. The marker remains until reviewed.
3. M3 must add the [two SSH host blocks](../services/abort_helper/ssh_config)
   to the existing mgmt config, preserving the firewall and listing blocks.
   Pin verified public host keys in `/etc/rrb/abort_known_hosts` and provision
   the two systemd credentials named in `evaluator.service`.

The evaluator writes `abort.pending` beside the service alert spool.
An unsuccessful request leaves it for the next poll, including after a
restart. Both endpoints must return success with empty stdout. Repeated
requests preserve existing markers. No automatic release occurs. Check the
service journal for delivery results. An alert alone does not prove abort.

During the coordinated drill verify exit code 3 before any repo writes,
then between batches with no snapshot added to the next repo. Separately
check the snapshot count for a running batch interrupted during the drill
and verify that at least two clean generations remain. Confirm both
receivers and service state before authorizing any recovery or reset.
