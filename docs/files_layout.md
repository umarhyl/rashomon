# mgmt-01 local file layout (what the dashboard reads)

Owner: M4 · The dashboard is a PURE LOCAL FILE READER over these paths.
`dash/puller.py` is the only network component (sftp tmp+rename atomic publish).

```
/var/lib/rrb/
  alerts/alerts.jsonl            # alert/1 records, pulled from evaluator output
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
