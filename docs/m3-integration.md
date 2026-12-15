# M3 integration on mgmt-01

M3 uses personal SSH for administration of mgmt-01 and app-01. M1 owns
fw-01. Do not use a personal or bootstrap account for the scheduled pulls.

## Read-only inputs

The two alias names below are proposed local names in /etc/rrb/ssh_config
on mgmt-01. Each needs a restricted user, dedicated identity and verified
host key. The remote owner must enforce a fixed command with no shell,
forwarding or PTY. Both exporters must return nonzero on failure.

| Owner | SSH alias | Request | Required stdout |
| --- | --- | --- | --- |
| M2 + M3 on app-01 | rrb-app-listing | listing | Complete metadata for /srv/pubfiles using the format below |
| M1 on fw-01 | rrb-fw-journal | journal | Kernel journal JSON lines for the current boot matching the deployed deny prefix, including __CURSOR and _TRANSPORT |

Expected exporter output can be produced with these fixed commands on the
respective hosts. No caller-provided arguments are needed.

```sh
find /srv/pubfiles -type f -printf '%P\0%T@\0%s\0'
journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '
```

## Manual checks

After the final M5 policy is available, run from the repo root on mgmt-01
with the service identity and a private writable spool directory.

```sh
python3 -m tools.policy_sync --check
python3 -m services.evaluator.pull
python3 -m services.poller_fwjournald "$HOME/fw.jsonl"
```

The evaluator prints alert/1 JSON lines on stdout. The first successful
listing establishes a baseline. A failed pull emits sensor-offline once per
outage. The action field requests containment. A separate abort helper
must execute and verify it. Do not count a fixture run as live evidence.

The firewall collector runs once and deduplicates by journal cursor in its
own spool. M4's puller owns the dashboard files. For G2 verify a fresh
real drop and check that repeating the pull adds no duplicate row.
