# Runtime manifest (M5 freezes at D6)

STATUS: skeleton — each row owner contributes their rows on deploy days.
Corrections applied: fw-01 = nftables (course canon); port 873 PURGED from
all rules (sshfs rides 22).

| VM | Packages (pinned) | Config files | systemd units | Ports | Users | Row owner |
|---|---|---|---|---|---|---|
| fw-01 (10.11.99.5) | Ubuntu 24.04 LTS, nftables | /etc/lab/fw/nftables.conf (named-set zones, policy drop, ct established accept, mgmt SSH, logged drops; NO 873) | — | 22 (mgmt→fw only) | fwadmin | M1 |
| app-01 (10.11.10.5) | Ubuntu 24.04, openssh-server, python3, inotify-tools (sensor only if built). NO restic, NO rsync | /etc/ssh/sshd_config.d/rrb.conf (ForceCommand internal-sftp, restricted key, ChrootDirectory); root-owned authorized_keys + watched trees; decoy /srv/pubfiles = only app-user-writable | sensor.service + WatchdogSec (if built) | 22 only | appuser, sftp-pull | M1/M2/M3 |
| db-01 (10.11.20.5) | as app-01; watched tree = dumps dir | as app-01 | sensor (optional) | 22 only | dbuser, sftp-pull | M1/M2 |
| bkup-01 (10.11.30.5) | Ubuntu 24.04, restic 0.16.4-2ubuntu0.24.04.3 (apt, `apt-mark hold restic`; same pin on restore VM), sshfs 3.7.3-1.1build3, fuse3 3.14.0-5build1, openssh-client 1:9.6p1-3ubuntu13.20, azcopy 10.34.2 | /etc/rrb/restic-wrapper.conf (hosts/mounts/repos/ABORT path; env overrides); repos /srv/restic/prod-01\|db-01; /etc/restic/*.pwd root 0400 (escrow printed, never committed); mounts /mnt/pull/app-01,/mnt/pull/db-01 ro (mountpoint -q fail-closed) | restic-backup.service+.timer (abort-gated), snapshots-cache.service+.timer (root, 60 s), worm-copy.service+.timer (ABORT-gated, restic check first) | 22 (mgmt+prod), outbound 443→blob | root (service; hardening, no NOPASSWD) | M2 |
| mgmt-01 (10.11.90.5) | Ubuntu 24.04, python3.12, venv flask+cryptography (pinned, --require-hashes), gunicorn, az-cli, chrony, ansible-core (control node) | /var/lib/rrb/ per files_layout.md; gunicorn TLS 8443 self-signed | evaluator.service, puller.timer, poller-fwjournald.timer, poller-azactivity.timer | 22, 8443 (mgmt subnet) | mgmt, dashsvc | M3/M4 (M6: ansible) |
| restore VM (10.11.90.x) | Ubuntu 24.04, azcopy, restic (same pin as bkup) | fresh per drill; deallocated between drills; SSH-from-mgmt-only | — | 22 (mgmt only) | restoreop | M2/M4 |

## Open D0 decisions (record here when decided)

- [x] restic version pin: Ubuntu 24.04 apt 0.16.x, held with `apt-mark hold restic`; restore VM uses the same pin. Exact version string: `0.16.4-2ubuntu0.24.04.3` (verified on bkup-01, 2026-12-15). (M2, D0, decided)
- [ ] sensor inotify mechanism: inotifywait subprocess vs ctypes (M3, D0)
