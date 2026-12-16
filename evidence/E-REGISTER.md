# Evidence register (P-7)

Format: one row per artifact. Fill at commit time — never retro-fitted on D6.

| ID | Timestamp (UTC) | Artifact | Policy ref | Act/Card | Commit hash |
|----|-----------------|----------|-----------|----------|-------------|
| E-01 | 2026-12-13T04:05Z | G1 transit proof: app-01→db-01:5432 Connection REFUSED (round-trip through fw-01: UDR→NSG-transit→nft-allow→db RST) AND app-01→db-01:22 timeout (nft policy drop). Run-command transcripts in team log. | P-1 | Act 0 | (this commit) |
| E-02 | 2026-12-13T04:20Z | T-P1-udr-transit GREEN: UDR attached on snet-app/snet-db/snet-backup, fw-01 NIC IP forwarding enabled (test output in repo) | P-1 | Act 0 | (this commit) |
| E-03 | 2026-12-13T13:40Z | Cross-subscription transit proof (peering Connected): mgmt-01(10.12.90.5)→app-01:22 OPEN via fw-01; app-01→bkup-01:22 DROPPED + fw deny counter=4 packets logged (S4 path, cross-sub); bkup-01→app/db:22 OPEN (crown-jewel allow); bkup-01→app:873 timeout (873 purged everywhere) | P-1 | Act 0/S4 | (this commit) |
| E-04 | 2026-12-13T14:45Z | WORM scratch validation (scratch + scratch2 on strrbhub): version-level immutability retains ALL versions through overwrite (201 = new version, old retained) AND marker-delete (202 removes current pointer only); 2 versions survived every attack; policy-set requires control-plane immutabilityPolicies/write (data-plane role correctly lacks it) | P-2 | S2 rehearsal | (this commit) |
| E-05 | 2026-12-13T14:50Z | Production container worm-backups live: version-level WORM enabled + 30-day immutability (Unlocked until witnessed lock ceremony), 2 versions of test blob surviving overwrite attack; storage firewall default-deny (bypass None, shared-key disabled), only peer snet-mgmt via cross-sub VNet rule; mgmt-01 managed identity (20df950a) has Storage Blob Data Contributor scoped to the account | P-2, P-3 | Act 0/S2 | (this commit) |

## Rules

- Every claim sentence in report sections 4–8 carries an [E-xx] tag.
- Each member tags their OWN evidence; M5 only assembles.
- Evidence = committed artifact + commit hash in this register.
| E-15 | 2026-12-16T07:49Z | 🔒 WORM LOCK CEREMONY: worm-backups flipped Unlocked→Locked (30d, etag 8df592853d01561→8df5b493fc093e4) via az storage container immutability-policy lock, witnessed live by M3 (@umarhyl, project manager) viewing M1's monitor directly. Teeth proven: policy-shorten rejected (ContainerImmutabilityPolicyFailure); full-rights identity delete of db-01/config DENIED 409 BlobImmutableDueToPolicy (RequestId 07a07fee, 07:52:35Z); post-lock worm-copy run SUCCEEDED (status 0, meta logs 07:53/07:54); the 409 denial queryable in rrb-la Log Analytics. Container immutable until 2027-01-15. | P-2 | Act 2 / S2 | (this commit) |
