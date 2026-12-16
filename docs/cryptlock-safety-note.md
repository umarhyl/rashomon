# CryptLock-Lite Safety Note (ET234302 — Rashomon)

`tools/cryptlock_lite.py` is a ~120-line, sanctioned classroom ransomware simulator used solely for Act 1 (S1) of the Network Security (ET234302) final project.

## Hard Scope Pinning

- `ALLOWED_ROOT = Path("/srv/pubfiles")` is pinned at the top of `tools/cryptlock_lite.py`.
- The CLI cannot override `ALLOWED_ROOT`; any target resolving outside `/srv/pubfiles` raises `ValueError` before any filesystem walk begins.
- Directory traversal uses `followlinks=False`, skips symlinks, and verifies `path.resolve().relative_to(ALLOWED_ROOT.resolve())` on every candidate file so symlinks cannot escape the decoy tree.
- `/srv/pubfiles` contains only synthetic decoy files (dummy documents, invoices, sample assets). System directories (`/`, `/etc`, `/home`, `/srv/agent`) are unreachable.

## Triple Kill Switch

All three kill switches are checked before start and before every file encrypted, and are covered by unit tests in `tests/test_cryptlock_scope.py`:

1. **STOP file**: if `/srv/pubfiles/STOP` (or `--stop-file`) exists, execution halts immediately with `reason="stop-file"`.
2. **Hard runtime cap**: `MAX_RUNTIME_S = 30.0` seconds (CLI flags can only lower this cap, never raise it).
3. **Hard file-count cap**: `MAX_FILES = 500` files (CLI flags can only lower this cap, never raise it).

## Honest Behavior & Deliberate Omissions

- Encrypts decoy files with AES-256-GCM (`cryptography.hazmat.primitives.ciphers.aead.AESGCM`, random 96-bit nonce) and renames them `*.cryptlock` to produce genuine high-entropy writes.
- Writes a single `README_DEMO.txt` marked `SANCTIONED CLASS-PROJECT DEMO STRAIN` and prints an honest startup banner.
- **Deliberately absent**: no persistence (no cron, no systemd unit, no startup hook), no network or C2 imports (`socket`, `urllib`, `requests`, `subprocess` are absent and guarded by unit test), no lateral movement, and no anti-analysis.
- **Deployment rule**: never installed permanently on any VM; copied to `/tmp/` via `scp` for a coordinated drill and deleted immediately afterward.
