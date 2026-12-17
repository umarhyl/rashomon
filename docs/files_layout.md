# mgmt-01 local file layout (what the dashboard reads)

Owner: M4 · The dashboard is a PURE LOCAL FILE READER over these paths.
`dash/puller.py` is the only network component (sftp tmp+rename atomic publish).
The UI is React (compiled into `dash/static/`, built from `dash/frontend/`)
served by Flask (`dash/app.py`) with a read-only JSON API; React polls every
5 seconds and computes `MATCH` at render time from the recorded alert text
and the clause returned by `lib/policy_render.py`. Node.js is build-time only.

```
/var/lib/rrb/
  alerts/alerts.jsonl            # alert/1 records, pulled from evaluator output
  change-rate/change-rate.jsonl  # change-rate/1 samples, pulled from M3 spool
  deny/deny.jsonl                # DENIED/BLOCKED rows (fw drops + blob denials)
  snapshots/snap-app-01.json     # snap/1 caches (one per prod host)
  snapshots/snap-db-01.json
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
