# E-21 — First full automated drill cycle: dual-tree attack → detect → abort → recover → verify

Status: **DONE** — 2026-12-17, executed by M1 via `tools/drills/drill-full-cycle.sh`
(first live run of the rehearsal automation; also the first live pass of the
backup-integrity verification layer, merged same day as PR #32).

## Scope

Full ransomware drill + recovery cycle on BOTH watched trees, driven by the
operator-gated harness (D-10 compliant: phases run by hand, one at a time,
each gate confirmed). Recovery targets: pre-attack snapshots taken minutes
before the attack (app `65e093db…`, db `4c4e7efd…`), both verified clean by
the new integrity layer BEFORE the attack ran — the check that would have
caught E-20 on day one.

## Timeline (UTC, 2026-12-17 — all values from run logs)

| Phase | Time | Result |
|---|---|---|
| 0 deploy | 08:45:00 | simulators staged on both VMs, sha256 verified repo→VM |
| 1 attack | 08:45:24 | app: CryptLock-Lite 250 files encrypted (file-count cap); db: dbdump-shred-lite 3 dumps shredded (whole tree) |
| 2 detect | 08:45:58 | app: `mass-change` alert, 501 events > 200/10min threshold, `action: abort+quarantine`, **~35 s end-to-end**; db: 8 events, correctly below threshold (tree holds 3 files — see finding) |
| 3 abort | 08:58:35 / 08:59:09 | ABORT flags both hosts; restic-backup stopped + runtime-masked |
| 4 recover | 09:01–09:09 | clean trees restored from pre-attack snapshots (app 321 files, db 3 files); tarball transfer hash-verified; **app chroot bind remounted and re-verified non-empty (8 entries) — the E-20 gate held in a real post-attack recovery** |
| 5 verify | 09:21–09:23 | fresh backup `f01c35df` (333 entries, content assertion passed); worm-copy rc=0 both repos; **integrity layer live pass: check-app-01 `verified` 321/321 matched, db-01 `verified` 3/3, dashboard `/api/backup-events` showing the stream** |

Total attack→verified-recovery: ~37 min wall-clock (human-paced gates);
machine timings for the report: detection ~35 s, post-abort verified backup
within one cycle.

## What this run proved (three layers at once)

1. **The harness works** — first live execution, all six phases ran as scripted.
2. **The E-20 lessons hold** — bind re-verification and content assertions
   both executed and passed inside a genuine post-attack recovery.
3. **The integrity layer (PR #32) integrates** — the recovery's fresh
   snapshot was independently baseline-verified by the new pipeline within
   one cache cycle and is visible on the dashboard.

## Findings (recorded honestly)

1. **db-01 has nothing to attack** (demo-design gap, with M3 for resolution):
   the watched tree holds 3 dump files; the shredder produced 8 change
   events — correctly below the frozen P-5a threshold (200/10min, hardcoded
   in `services/evaluator/__init__.py`, not tunable — good). A meaningful db
   demo needs a grown decoy tree (→ generator + fresh snapshot + regenerated
   db baseline) or an honest reframe of the db attack as below-threshold.
   The dual-monitoring itself works: change-rate stream carries both
   app-01 and db-01 rows every 30 s.
2. **Harness bugs found by the run** (fixed same day, PR #33): runtime-mask
   asymmetry (abort's plain `mask` left `/run/systemd` mask that verify's
   plain `unmask` missed — post-recovery backup silently skipped); non-POSIX
   `[[ ]]` assertions under run-command's sh; laptop-side timestamp
   expansion. All fixed; assertions now fail loudly (VERIFY_FAIL).
3. **`/var/tmp` sticky-bit**: run-command (non-root) cannot create files in
   /var/tmp on bkup-01; the harness's recover packaging must use /tmp.
   (Observed live; recover phase workaround used /tmp — script updated
   expectations accordingly.)

## Artifacts

- Drill evidence trees archived on the VMs: `/srv/pubfiles-drill-evidence/`
  (app-01, encrypted state) — db-01's shredded files were restored over;
  the shred key-evidence file was captured before cleanup.
- Full phase logs: M1 session transcript (this run).
- Pre-attack snapshots: app `65e093dbc55ae12c…`, db `4c4e7efdd194c49f…`
  (both integrity-verified pre-attack).
