# Grafana integration

Grafana is the dashboard for the existing read-only Flask API on `mgmt-01`;
the evaluator remains the detection authority. D-20 records the change from
D-19 and the deviation from the original browser-side MATCH requirement.
The Infinity data source reads `https://127.0.0.1:8443` and validates the
server certificate against the existing local certificate. It is restricted
to that host. No backup credentials are exposed to Grafana.

`integration.py` defines the datasource and seven panels. It contains no
credentials or certificates. The deployed Grafana database persists in
Docker volume `rrb-grafana-data`; Infinity plugin version 4.1.9 is installed
in that volume. The `rrb-grafana` container binds only to `127.0.0.1:3000`.
The Flask API, puller, and evaluator must be running for current data. The
change-rate status panel shows stale or incomplete observation coverage.
The graph shows separate app-01 and db-01 series. DB monitoring covers the
dump directory, not database internals; fewer than 201 changed files do not
trigger the frozen mass-change threshold.

Access from an authorized administrator's laptop:

```sh
ssh -N -L 127.0.0.1:3000:127.0.0.1:3000 rrb-bastion
```

Open `http://127.0.0.1:3000/d/rashomon-overview/`. Grafana login is required;
SSH MFA remains a separate control and must be verified before claiming P-4.
The Grafana MATCH column compares the two API strings in the datasource query;
it does not perform the original plan's browser-side comparison.
The dashboard displays times in Asia/Jakarta (WIB); the underlying records
retain their original UTC timestamps for evidence and processing.

Tests: `python3 -m pytest tests/test_grafana_integration.py` and
`python3 tools/policy_sync.py --check`. After deployment, verify each query
through Grafana and check the snapshot and change-rate timestamps. A blank
series or stale data is not evidence of a healthy producer.
