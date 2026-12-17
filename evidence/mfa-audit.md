# Privileged Access MFA Audit (P-4 / E-10)

**Owner:** M5 (`@queenta-wijaya`) · **Status:** pending verification

P-4 requires MFA for administrative console logins. Evidence must establish
enforcement on each relevant access path; an enrolled authenticator or an
account security-info page alone does not prove enforcement.

| Access path | Status | Evidence needed |
|---|---|---|
| Azure administrative console | Pending | Redacted evidence of MFA enforcement for accounts with administrative access |
| SSH to `mgmt-01` / bastion | Not currently enforced | MFA was tested, then rolled back on 2026-12-17; re-enable and test successful login and bypass paths |
| Grafana dashboard | Pending | Verify MFA on the actual dashboard access path, including alternate routes |

Do not commit screenshots with account identifiers, recovery codes, tokens, or
other secrets. Record redacted results and timestamps here after verification;
E-10 remains pending until the required access paths have been checked.
