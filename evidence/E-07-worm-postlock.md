# E-07 — T-P2-worm post-lock pass on the production locked container

Status: **DONE** — 2026-12-16T16:00Z, executed by M1 (team-lead-approved ops
run) from `bkup-01` using the production worm-copy managed identity (D-18:
**Storage Blob Data Contributor** scoped to `strrbhub` — i.e. RBAC fully
permits the operations; every denial below comes from the immutability layer,
not from missing permissions).

This corrects the register row's original expectation: with version-level
WORM (E-04/E-05 design), an overwrite does **not** return 409 — it creates a
new version while the original version is **retained and undeletable**. The
immutability teeth are on *destruction*, which is what E-06 already proved and
what this run re-proves on the post-lock container. Recording reality, not
the pre-run wording.

## Run

- Control host: `bkup-01` (10.12.30.5, rrg-peer). Tool: checksum-pinned
  `/usr/local/bin/azcopy`, `AZCOPY_AUTO_LOGIN_TYPE=MSI` (same path as the
  production `worm-copy` service).
- Probe blob: `worm-backups/e07-probe/probe-20261216T160017Z.txt`
  (52-byte text payload; deliberately under a dedicated `e07-probe/` prefix).

## Phase 1 — upload new blob (expect: allowed)

`azcopy copy` → rc=0, 52 bytes transferred. Version created:
`2026-12-16T16:00:17.5778997Z`, Content-MD5 `i4zhg/ZVlX/3tXeVhwTRLQ==`.
**PASS** — post-lock the container still accepts new writes, matching the
post-lock worm-copy success recorded in E-06.

## Phase 2 — overwrite existing blob (expect per register: 409 — actual: new version, original retained)

`azcopy copy --overwrite=true` with a different 37-byte payload → rc=0.
Version listing (`comp=list&include=versions`, OAuth + `x-ms-version:
2021-08-06`) shows BOTH versions:

| VersionId | IsCurrentVersion | Content-MD5 |
|---|---|---|
| 2026-12-16T16:00:17.5778997Z | — (original) | i4zhg/ZVlX/3tXeVhwTRLQ== |
| 2026-12-16T16:00:22.5801533Z | true | v4Qn+p56HIbMrnisTn2BTA== |

**PASS (as designed)** — the attacker-writable current version changed, but
the original generation **survives with its own version id and checksum**.
This is the version-level WORM guarantee from E-04, now proven on the locked
production container: even Storage-Blob-Data-Contributor-level access cannot
destroy a prior generation. (Restic repositories only ever append new blobs,
so the overwrite path is not part of the backup flow.)

## Phase 3 — delete blob (expect: 409)

`azcopy remove` → rc=1, job `3d3e0535-360c-2541-7a86-0071bea405a1`
(`1 Failed, 0 Completed`). Azcopy job log:

```
2026/12/16 16:00:27 ERR: [P#0-T#0] https://strrbhub.blob.core.windows.net/
worm-backups/e07-probe/probe-20261216T160017Z.txt: 409: DELETE ERROR -
409 This operation is not permitted as the blob is immutable due to a policy..
X-Ms-Request-Id: ae3736cb-501e-0008-7076-8ddb70000000
```

**PASS** — HTTP 409, `X-Ms-Request-Id ae3736cb-501e-0008-7076-8ddb70000000`,
immutable-due-to-policy, consistent with E-06's teeth proof.

## Verdict

T-P2-worm post-lock: **upload allowed, prior generation retained on
overwrite, delete denied 409** — the locked container behaves exactly as the
P-2 design requires. The probe blob and both versions remain in the container
for the 30-day retention window (until 2027-01-15) as physical proof.
