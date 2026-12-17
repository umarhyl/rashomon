# mgmt-01 local file layout (what the dashboard reads)

Owner: M4 · The dashboard is a PURE LOCAL FILE READER over these paths.
`dash/puller.py` is the only network component (sftp tmp+rename atomic publish).
Grafana reads the read-only Flask JSON API (`dash/app.py`) through the
Infinity data source. The data source compares the recorded alert text with
the clause returned by `lib/policy_render.py`. See D-20 for the deviation
from the original browser-side MATCH design.

```
/var/lib/rrb/
  alerts/alerts.jsonl            # alert/1 records, pulled from evaluator output
  change-rate/change-rate.jsonl  # change-rate/1 samples, pulled from M3 spool
  deny/deny.jsonl                # DENIED/BLOCKED rows (fw drops + blob denials)
  snapshots/snap-app-01.json     # snap/1 caches (one per prod host)
  snapshots/snap-db-01.json
  snapshots/check-{app,db}-01.json # backup-check/1 observations
  backup-events/backup-events.jsonl # backup-event/1 from mgmt evaluator
  ledger/ledger-app-01.jsonl     # sensor event ledger (visual feed; optional)
  ledger/hb-app-01.jsonl         # hb/1 heartbeats (optional sensor)
  restore/restore-latest.jsonl   # restore/1 event stream (RTO authority)
```

## Rules

- Single writer per file (the puller), O_APPEND + fdatasync, atomic
  tmp+rename publish; readers skip partial trailing lines (`lib/wire.py`).
- Dashsvc (non-root) reads ONLY this tree; repo passwords never appear.
- Files map 1:1 to `schemas/*.json` contracts.
- Puller ingests M3 spools from
  `/var/lib/rrb-m3/{alerts,change-rate,fw,azure}.jsonl`
  (validated, combined for deny, deduplicated across repeated reads), pulls
  `snap-*.json` from `bkup-01` (writing `snap-app-01.json` from
  `snap-prod-01.json`), and pulls `restore-latest.jsonl` from `restore-01`.
