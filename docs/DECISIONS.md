# DECISIONS.md — architecture decision log

Each entry: context → decision → why. Written so nobody (human or agent)
relitigates settled ground. Append-only; new decisions go at the bottom.

Format: `D-## | date | decision | rejected alternatives + why`

---

D-01 | 2026-12-10 | Locked copy = Azure Blob WORM (container-level 30-day
retention), NOT a disk/VM on the backup zone. | Rejected: a locked dir on
bkup-01 (root can rm its own "immutable" copy — fails the delete-the-backups
card); a 6th VM (extra cost, same flaw). Only the storage control plane
survives full bkup-01 credential compromise.

D-02 | 2026-12-10 | Backup transport = sshfs read-only bridge on bkup-01;
restic backs up the LOCAL mount. | Rejected: naive "restic over SSH"
(restic backup only reads local paths — silently becomes push); rest-server
(adds a forbidden listener on bkup-01 and inverts to push).

D-03 | 2026-12-10 | Port 873 purged from all firewall specs. | rsync is
not in the stack; 873 is rsync-daemon-mode-only. The original crown-jewel
rule included it by error. sshfs and every pull ride 22.

D-04 | 2026-12-10 | Detection authority = mgmt-01 evaluator pulling
full-listing diffs (≤30 s). Prod inotify sensor is optional telemetry. |
Rejected: authoritative detection on prod (attacker-suppressible via SIGKILL/
IN_MOVE_SELF; a prod daemon cannot reach mgmt without a prod→mgmt allow rule
that guts P-1). Killing the sensor now costs the attacker containment
(fail-safe abort), not silence.

D-05 | 2026-12-10 | The monolithic "detection daemon" is split: prod sensor
(telemetry) / mgmt evaluator (verdict+alerts) / bkup systemd job runner. |
Rejected: daemon-owns-scheduler (merges the ransomware-tripping component
with the privileged key-holding job — exactly what P-3/P-5 separate).

D-06 | 2026-12-10 | Abort = ABORT flag gate (pre-flight + between-batches)
+ mgmt `systemctl stop/mask` on bkup + restic atomicity. | Rejected: SIGTERM
as primary (abort-before-start > abort-mid-run); sudoers NOPASSWD anywhere
(new credential surface contradicting P-3).

D-07 | 2026-12-10 | WORM container-level retention LOCKED once via
Portal/ARM by a human; SAS cannot create/lock policies. | Locks are
irreversible — scratch-container validation is mandatory before touching
the real container. Copy SAS = create-only (`sp=c`), verified by test.

D-08 | 2026-12-10 | Dashboard = 4 panels, pure local-file reader; alert text
rendered from policy by one shared `lib/policy_render.py`. | Rejected:
Grafana+Loki (infrastructure to babysit, same visible outcome); websockets
(5 s fetch polling is simpler and looks live). Pollers carry S2/S4 evidence
independent of the UI.

D-09 | 2026-12-10 | Graded S3 restore = isolated restore VM in snet-mgmt
via fresh read-SAS (sp=rl) from the locked copy. | Rejected as primary:
bkup-pushes-to-prod (writing onto the host just proven compromised muddies
the S1 story) — survives only as a labeled secondary for non-ransomware
recovery.

D-10 | 2026-12-10 | Team is 6 members; M6 = Ansible orchestration + ops.
| Ansible is agentless SSH-only from mgmt-01 (P-1-clean); used for
bootstrap/reset/rebuild/stop-all, NEVER live demo acts; raw runbook
fallback in docs/runbook.md.

D-18 | 2026-12-15 | WORM copy step authenticates from bkup-01 via its
MANAGED IDENTITY (Storage Blob Data Contributor scoped to strrbhub) as the
primary path; create-only SAS (sp=c) retained for the sas_check gate test
and as the alternate. Storage firewall: cross-sub VNet rules for BOTH peer
snet-mgmt and snet-backup (service endpoints on both). Verified from
bkup-01 itself (IMDS token -> container list -> HTTP 200). | Rejected:
SAS-in-config as sole mechanism (a secret file to manage when the VM
already has a perfectly scoped identity); routing copy through mgmt (breaks
the backup-zone self-sufficiency story). Merges with main's D-11..D-17.
