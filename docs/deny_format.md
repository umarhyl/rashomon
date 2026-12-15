# Deny format (DENIED/BLOCKED rows)

Owner M3. The firewall collector reads the restricted journal export.
The Azure collector uses the service's authenticated Azure CLI on mgmt-01.
Both collectors emit [deny/1](../schemas/deny.json).

JSONL, one row per denied/blocked event:

```json
{"schema":"deny/1","source":"fw|activity-log|storage-blob","ts":"<iso8601 mgmt clock>",
 "card":"S2|S4","src":"<ip or principal>","dst":"<target>",
 "action":"<attempted action>","result":"DENIED","detail":"<log line ref>"}
```

- `activity-log` records S2 control-plane container deletes rejected as Forbidden.
- `storage-blob` reads [Blob resource logs](https://learn.microsoft.com/en-us/azure/storage/blobs/monitor-blob-storage-reference)
  from `strrbdiag` or the equivalent StorageBlobLogs table. Only the path
  from the request URI is retained. The detail includes the request time
  and correlation ID for matching evidence.
  S2 covers selected delete and write requests denied with 403 or an
  immutability-specific 409. S4 covers denied reads and listings (403).
  A denial alone cannot establish identity misuse or prove immutability.
  Check the referenced request and actor before attributing it in evidence.
- `fw` records S4 production-to-backup drops with their journal cursor.
- `ts` is the mgmt collection time. Use the original event timestamp when
  measuring latency. The [Activity Log](https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/activity-log)
  can arrive several minutes late, so polling alone cannot guarantee P-5b.
- Pollers run regardless of dashboard panel state — they are the S2/S4
  evidence machines, not UI furniture.
