# Runtime manifest (M5 freezes at D6)

STATUS: fw-01/app/db/bkup/mgmt rows reflect the DEPLOYED state (2026-12-13).
Corrections applied: fw-01 = nftables (course canon); port 873 PURGED from
all rules (sshfs rides 22). SPLIT TOPOLOGY (D-11): hub subscription hosts
fw/app/db; peer subscription hosts bkup/mgmt/restore, joined by cross-tenant
peering (Connected) — everything transits fw-01 via UDRs on both sides.

| VM | Packages (pinned) | Config files | systemd units | Ports | Users | Row owner |
|---|---|---|---|---|---|---|
| fw-01 (10.11.99.5, hub, B2ats v2) | Ubuntu 24.04 LTS, nftables, tcpdump, netcat-openbsd | /etc/lab/fw/nftables.conf (named sets: zone_prod=10.11.10.0/24+10.11.20.0/24, zone_bkup=10.12.30.0/24, zone_mgmt=10.11.90.0/24+10.12.90.0/24; policy drop; ct established accept; mgmt admin; backup pull 10.12.30.5→prod:22; app→db:5432; logged prod→bkup deny) + /etc/sysctl.d/99-fwd.conf (ip_forward=1) + NIC IP forwarding ON | nftables.service | 22 (mgmt→fw only) | azureuser | M1 ✅ |
| app-01 (10.11.10.5, hub, B2s v2) | Ubuntu 24.04, openssh-server (stock). NO restic, NO rsync | pending: /etc/ssh/sshd_config.d/rrb.conf (ForceCommand internal-sftp, restricted key, ChrootDirectory) once M2 deploys accounts; root-owned authorized_keys + watched trees; decoy /srv/pubfiles = only app-user-writable (M2 D2) | sensor.service (M3, if built) | 22 only | azureuser | M1 ✅ / M2 ⏳ |
| db-01 (10.11.20.5, hub, B2s v2) | as app-01; watched tree = dumps dir | as app-01 (M2 D2) | sensor (M3, optional) | 22 only | azureuser | M1 ✅ / M2 ⏳ |
| bkup-01 (10.12.30.5) | Ubuntu 24.04, restic 0.16.4-2ubuntu0.24.04.3 (apt, `apt-mark hold restic`; same pin on restore VM), sshfs 3.7.3-1.1build3, fuse3 3.14.0-5build1, openssh-client 1:9.6p1-3ubuntu13.20, azcopy 10.34.2 | /etc/rrb/restic-wrapper.conf (hosts/mounts/repos/ABORT path; env overrides); repos /srv/restic/prod-01\|db-01; /etc/restic/*.pwd root 0400 (escrow printed, never committed); mounts /mnt/pull/app-01,/mnt/pull/db-01 ro (mountpoint -q fail-closed) | restic-backup.service+.timer (abort-gated), snapshots-cache.service+.timer (root, 60 s), worm-copy.service+.timer (ABORT-gated, restic check first) | 22 (mgmt+prod), outbound 443→blob | root (service; hardening, no NOPASSWD) | M2 |
| mgmt-01 (10.12.90.5, peer, B2ats v2) | Ubuntu 24.04 + az-cli (preinstalled on Azure image); python3.12 + cryptography 41.0.7; venv flask + gunicorn + jsonschema + chrony + ansible-core (M4/M6); node only at frontend build time | /var/lib/rrb-m3/{alerts,fw,azure}.jsonl (M3 active); /var/lib/rrb/ per files_layout.md (M4); compiled React assets dash/static/; gunicorn TLS 8443 (M4); managed identity enabled (obj 20df950a, Storage Blob Data Contributor on strrbhub) | evaluator.service, poller-fwjournald.timer, poller-azactivity.timer (M3 ✅); puller.service/.timer, dashboard.service (M4 ⏳ deployed pending) | 22, 8443 (mgmt subnet) | azureuser, rrb-m3 (M3), dashsvc (M4) | M1 ✅ / M3 ✅ / M4 ⏳ |
| restore-01 (10.12.90.10, peer, B2ats v2) | Ubuntu 24.04; azcopy+restic to be installed per-drill (M4) | fresh per drill; DEALLOCATED between drills; SSH-from-mgmt-only (nsg-peer-edge transit+ssh rules) | — | 22 (mgmt only) | azureuser | M1 ✅ / M4 ⏳ |

STORAGE (P-2): strrbhub (hub sub, Standard_LRS): shared-key DISABLED,
default-deny, bypass None, sole network rule = peer snet-mgmt (cross-sub
VNet rule). Container worm-backups: version-level WORM + 30-day immutability
(UNLOCKED until witnessed ceremony, D-16). Restore selects by version ID.
Scratch containers (1-day policies) may be deleted after 2026-12-14.

## Open D0 decisions (record here when decided)

- [ ] restic version pin: apt 0.16.x vs official static 0.17.x (M2, D0)
- [ ] sensor inotify mechanism: inotifywait subprocess vs ctypes (M3, D0)
