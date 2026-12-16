# Golden alert fixtures — coverage & provenance status

All seven alert types defined in `policies/alert_policy.txt` have a golden
fixture here and one line each in `alerts.jsonl`. Every `policy_text` is
generated via `lib/policy_render.py` (verified by the schema test), never
hand-written.

## Live-emitter status (as of 2026-12-16)

| Alert type | Live emitter | Evidence |
|---|---|---|
| mass-change | ✅ evaluator (mgmt-01) | E-11 (13.1 s latency, live) |
| fw-drop | ✅ deny_alerts.py (mgmt-01) | E-14 (38.7 s end-to-end, live) |
| blob-delete-attempt | ✅ deny_alerts.py (Log Analytics poller) | E-13 (live 403) |
| sensor-offline | ✅ evaluator (heartbeat/poll continuity) | E-11 mechanism |
| credential-abuse | ❌ **fixture-only** — emitter is M3 backlog (issue #4, F-06/P-5a) | — |
| sensor-suppressed | ❌ **fixture-only** — simulated scenario (attacker stalls heartbeat while writer active); mgmt poll-continuity fail-safe is the live backstop | — |
| ledger-tamper | ❌ **fixture-only** — simulated scenario (evaluator cross-check finds sensor ledger vs mgmt listing delta) | — |

The three fixture-only types exercise the schema, the verbatim policy
contract, and the dashboard rendering path; they make **no claim of live
emission**. M4's dashboard must treat them identically to live alerts.
The coverage test (`test_all_alert_policy_types_have_fixtures`) pins the
fixture set to the alert_policy entry set so this table cannot silently
shrink.
