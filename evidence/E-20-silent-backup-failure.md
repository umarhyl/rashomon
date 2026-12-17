# E-20 — Silent backup-failure incident: discovery, root cause, recovery

Status: **RESOLVED** — discovered 2026-12-17 by M1 during the post-rebuild
ransomware validation drill; recovered and verified same day. Recorded as an
ops incident (P-7 audit trail), not a demo Act.

## What happened

During the Dec-17 post-rebuild validation drill (CryptLock-Lite @ 06:38:16Z,
250 files encrypted, detected 17.5 s, abort executed per E-12 procedure), the
recovery step could not restore from the most recent snapshots — and
investigation revealed a **24-hour silent backup failure**:

- The Dec-16 E-11 CryptLock drill's post-attack cleanup recreated
  `/srv/pubfiles` on app-01 **while the read-only bind mount
  `/srv/sftp/pubfiles` still referenced the pre-cleanup inode**
  (bind went stale at 2026-12-16T06:41Z: nlink 0, size 0).
- Every sshfs pull, every restic backup, and every WORM copy from
  **2026-12-16T07:00Z to 2026-12-17T07:00Z captured an empty tree**
  (snapshots `8d5e3d45` … `805837eb`: 4 directory entries, 0 files).
- The failure was **invisible to every control**: the evaluator watches file
  *changes* on prod (which worked), snapshots-cache reported each new
  generation as *fresh* (freshness, not content), worm-copy shipped the empty
  repo state to the immutable container without complaint, and the dashboard
  showed green freshness. RPO during the window was effectively infinite.

**What survived untouched**: all pre-attack data — locally (snapshots
`fa4b784e` Dec-16 06:01, `c14422b8` Dec-15, and earlier: 333 entries, full
321-file tree) and in WORM (immutable, versioned). E-15 and E-17 restore
proofs anchored pre-attack snapshots and remain valid. Detection, abort, and
immutability all worked as designed; the data plane of the pull chain is what
broke.

## Discovery timeline (2026-12-17, UTC)

| Time | Event |
|---|---|
| 06:38:16 | Validation drill: CryptLock-Lite encrypts 250 files (140 ms, file-count cap) |
| 06:38:33.7 | `mass-change` alert (17.5 s detection, file_count 501, action abort+quarantine) |
| 06:40–06:41 | Abort per E-12: flags on both hosts, restic-backup stopped+masked |
| ~06:43 | Recovery attempt from `805837eb` restores **0 files** — snapshot empty |
| 06:44–06:50 | Root cause: snapshot listing shows empty generations since Dec-16 07:00; bind-mount corpse found on app-01 (`/srv/sftp/pubfiles`, stale since Dec-16 06:41) |
| ~06:55 | Bind fixed (umount stale, remount per fstab spec) — chroot sees the tree again |
| ~06:58 | Clean tree restored on app-01 from `fa4b784e` (321 files, 0 `.cryptlock`); **baseline verify: `OK: manifest matches`** (canonical E-08 tooling); encrypted state archived to `/srv/pubfiles-cryptlock-evidence/` |
| 07:00 | ABORT flags lifted, restic-backup unmasked; stale restic locks cleared (2 locks from the 06:48 abort) |
| 07:00:10 | Fresh backup `3dcb6f78` — **333 entries, full content restored** |
| 07:08 | worm-copy re-enabled (config lost `auth_mode: msi` in the rebuild — D-18 restored; container URL drop-in added); upload rc=0 both repos |
| 07:09:43 | WORM verified: `3dcb6f78befd…` present in the immutable container |

## Root causes (three, stacked)

1. **Mechanical**: post-attack watched-tree recreation left a stale bind mount
   (the reset/cleanup procedure never re-verified the bind).
2. **Design gap**: no control asserts backup **content** — "snapshot created"
   passed everywhere while "snapshot has the watched tree" was never checked.
3. **Rebuild regression**: the re-provisioned bkup-01 lost two wrapper config
   facts (`auth_mode: msi`, container-URL environment), which surfaced only
   when worm-copy was next exercised. Playbooks deploy config *presence*, not
   parity with the runtime state that had accreted manually.

## Follow-ups

- **Control gap → new detection**: backup-content assertion (empty/fresh
  snapshot alarm). Raised with M3/M5 (issue #4) — likely a new alert type,
  which touches the frozen alert policy: M5 owns the freeze ceremony.
- **Reset procedure**: the cleanup flow must remount and re-verify the bind
   after any watched-tree recreation (M1 automation playbook planned; also
   worth a line in the reset-rehearsal runbook).
- **E-09 correction**: this register row's "27+ clean generations" claim is
   amended below — generations in the failure window were empty shells.

## Why this is strong evidence, not just an incident

The project's own rehearsal discipline found a failure that no unit test,
gate, or panel caught — a real ransomware-adjacent failure mode (attack
collateral breaking the backup path silently), root-caused with the immutable
backup still safe, recovered from a pre-attack generation with baseline
verification, and the control gap identified for closure. This is the
P-7 audit trail working.
