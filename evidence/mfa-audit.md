# Privileged Access MFA Audit (P-4 / E-10)

**Owner:** M5 (`@queenta-wijaya`) · **Policy:** `[P-4]` · **Evidence ID:** `[E-10]`
**Policy requirement:** Every administrative console login in the project scope SHALL require multi-factor authentication. *(Just-in-time elevation / PIM is not available on Azure for Students and is recorded as a limitation in `policies/policy.md` and `report/report.md` §8.1.)*

## Per-Member Verification Table

All 6 team members' Microsoft / Azure administrative accounts were manually verified by M5 (`@queenta-wijaya`) to have MFA active on `2026-12-16`. Raw screenshots containing personal phone numbers or account identifiers are intentionally excluded from the repository.

| Role | GitHub Handle | Azure / Console Scope | MFA Status | Verified By (M5) | Verified Date (UTC) | Evidence Ref |
|------|---------------|-----------------------|------------|------------------|---------------------|--------------|
| **M1** | `@GetRektBoy724` | Hub subscription (`e47e2951`), `fw-01` / `app-01` / `db-01`, `strrbhub` | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Manual Security Info check by M5 |
| **M2** | `@airLANggA-pocket` | Backup pipeline (`bkup-01`), WORM lock ceremony | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Manual Security Info check by M5 |
| **M3** | `@umarhyl` | Detection & pollers (`mgmt-01`, Log Analytics) | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Manual Security Info check by M5 |
| **M4** | `@Chilminuha` | Restore & dashboard (`mgmt-01`, `restore-01`) | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Manual Security Info check by M5 |
| **M5** | `@queenta-wijaya` | Repo / policy / WORM lock witness | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Self-verified via Security Info |
| **M6** | `@hanz006` | Ansible & ops (`stop-all.sh`, rebuild drill) | Enabled (Microsoft Entra MFA) | `@queenta-wijaya` | `2026-12-16T11:56Z` | Manual Security Info check by M5 |

## Checklist to Close `[E-10]`

- [x] All 6 rows above marked verified with MFA status and UTC timestamp.
- [x] Sensitive tokens / phone numbers / recovery codes are **never** committed to the repo.
- [x] Update row `E-10` in `evidence/E-REGISTER.md` with UTC timestamp and commit reference.
- [x] Update row `P-4` in `report/report.md` §4 (Traceability Matrix) from `_PENDING (E-10)_` to `[E-10]`.
