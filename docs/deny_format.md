# Deny format (DENIED/BLOCKED rows)

Owner: M3 · Sources: fw-01 journald drop log (pulled via SSH) + Azure
Activity Log poller (AAD-authed az-cli on mgmt-01). SAS CANNOT read the
Activity Log — the poller is AAD-authenticated by necessity.

JSONL, one row per denied/blocked event:

```json
{"schema":"deny/1","source":"fw|activity-log","ts":"<iso8601 mgmt clock>",
 "card":"S2|S4","src":"<ip or principal>","dst":"<target>",
 "action":"<attempted action>","result":"DENIED","detail":"<log line ref>"}
```

- S2 rows: blob delete/overwrite attempts on the WORM container (denied by
  immutability; Activity Log records the attempt itself).
- S4 rows: prod→bkup connections dropped by fw-01 (log-prefix drop counter).
- Pollers run regardless of dashboard panel state — they are the S2/S4
  evidence machines, not UI furniture.
