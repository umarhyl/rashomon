# Evidence register (P-7)

Format: one row per artifact. Fill at commit time — never retro-fitted on D6.

| ID | Timestamp (UTC) | Artifact | Policy ref | Act/Card | Commit hash |
|----|-----------------|----------|-----------|----------|-------------|
| E-01 | 2026-12-13T04:05Z | G1 transit proof: app-01→db-01:5432 Connection REFUSED (round-trip through fw-01: UDR→NSG-transit→nft-allow→db RST) AND app-01→db-01:22 timeout (nft policy drop). Run-command transcripts in team log. | P-1 | Act 0 | (this commit) |
| E-02 | 2026-12-13T04:20Z | T-P1-udr-transit GREEN: UDR attached on snet-app/snet-db/snet-backup, fw-01 NIC IP forwarding enabled (test output in repo) | P-1 | Act 0 | (this commit) |

## Rules

- Every claim sentence in report sections 4–8 carries an [E-xx] tag.
- Each member tags their OWN evidence; M5 only assembles.
- Evidence = committed artifact + commit hash in this register.
