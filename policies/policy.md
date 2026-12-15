# Security Policy — RRB (Ransomware-Ready Backup)

STATUS: **DRAFT for D0 sign-off — must be frozen before any Azure resource is built.**
Every alert's title embeds its policy ID; alert body text is rendered from this
file verbatim via `lib/policy_render.py` (`tools/policy_sync.py --check` = 0 drift).

## P-1 — Backup isolation and credential asymmetry

Backup replication SHALL be pull-only from the dedicated backup zone: the
backup server initiates every connection; the private pull key exists only on
bkup-01; production systems hold no credentials that reach any backup
resource; the backup zone accepts inbound connections only from mgmt-01.

## P-2 — Immutability and retention

Recovery data SHALL reside in WORM (immutable) storage under a container-level
time-based retention of 30 days, locked before first upload; deletion or
modification of locked recovery data SHALL be denied to every identity,
including the backup service identity, before retention expiry.

## P-3 — Least-privilege backup identity

The backup service identity SHALL be non-interactive and write-only to the
locked copy (create permissions only, no read or delete rights); the
pull account on production SHALL be restricted to read-only access to the
designated watched trees, with no shell, no port forwarding, and no access
outside its chroot.

## P-4 — Privileged access hardening

Every administrative console login in the project scope SHALL require
multi-factor authentication. (Just-in-time elevation is not available on
Azure for Students and is recorded as a limitation.)

## P-5 — Detection and response

**P-5a (thresholds).** An alert SHALL fire when more than 200 files change
within 10 minutes on any watched tree; when any deletion of locked recovery
data is attempted; when any connection from production toward the backup zone
is dropped; and when the backup identity is used outside the backup zone.

**P-5b (delivery).** Every alert SHALL be delivered to mgmt-01 within 120
seconds, with its policy ID in the title and the policy clause text verbatim
in the body.

**P-5c (fail-safe).** On a tripped mass-change threshold the affected backup
job SHALL abort and quarantine, with at least 2 clean generations retained;
loss of the on-host sensor (heartbeat or poll continuity) SHALL be treated
as a detection event of equal weight.

## P-6 — Recovery assurance

A restore from the locked copy to a clean, isolated restore host SHALL
complete within a recovery time objective of 30 minutes, with a recovery
point objective of 24 hours, evidenced by a timed drill whose timestamps and
checksum verification against the anchored baseline are recorded.

## P-7 — Audit and evidence

Every control SHALL produce committed evidence (logs, alerts, test outputs)
sufficient to demonstrate enforcement of P-1 through P-6; each evidence
artifact SHALL be registered with a unique identifier and commit hash.
