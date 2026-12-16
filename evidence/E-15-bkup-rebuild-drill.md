# E-15 — bkup-01 rebuild drill evidence

**Status: NOT RUN — this is a template, not P-6 evidence.**
Do not register it as completed until the drill output is captured, reviewed,
and committed. Never include a password, SAS, private key, or escrow material.

| Field | Recorded value |
|---|---|
| Drill date/time (UTC) | `[fill in]` |
| Operator / witness | `[fill in]` |
| Source WORM container | `[fill in; no SAS]` |
| Selected blob version manifest SHA-256 | `[fill in]` |
| Anchored baseline SHA-256 (app / db) | `[fill in]` |
| Restic snapshot ID (app / db) | `[fill in]` |
| Restore started / completed (UTC) | `[fill in]` |
| Elapsed time | `[fill in; must be <= 30 minutes]` |
| Restic check (app / db) | `[fill in]` |
| Checksum result (app / db) | `[exact matched / expected counts]` |
| Playbook run log | `[path; redact secrets before committing]` |
| Evidence commit hash | `[fill in when committed]` |

## Required output

```text
ansible-playbook playbooks/rebuild-bkup.yml -e @/etc/rrb/rebuild-inputs.yml
Started:  [UTC timestamp]
Finished: [UTC timestamp]
RTO:      [minutes]
app-01:   restic check [PASS/FAIL], checksum [matched]/[expected]
db-01:    restic check [PASS/FAIL], checksum [matched]/[expected]
Result:   [PASS/FAIL]
```

Attach the redacted Ansible output and the `baseline_manifest.py verify`
results. A successful play requires both exact manifest matches and an RTO
within 30 minutes; a partial restore is a failure, not a pass.

## P-6 / P-7 registration

After the live run, append the UTC timestamp, artifact path, `P-6`, drill
reference, and actual commit hash to `evidence/E-REGISTER.md`. This reserved
ID is not evidence until those fields refer to a completed, reviewed run.
