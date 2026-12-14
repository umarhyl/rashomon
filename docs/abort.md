# Abort contract (ABORT flag + job gating)

Owner: M3 + M2 · Encoded by `tests/test_abort_gate.py` (D1).

## Mechanism (frozen — software-layer review, R2/R3)

1. **ABORT flag file**: `/srv/agent/ABORT` on the prod host.
   - Presence gates the backup wrapper pre-flight AND between batches.
   - Written by the mgmt-01 evaluator (abort authority) via the restricted
     write path; checked by the restic wrapper on bkup-01's side of the bridge.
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
