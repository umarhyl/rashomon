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

D-11 | 2026-12-13 | VM hosting split across member subscriptions, joined by
cross-tenant VNet peering (hub-spoke NVA pattern, fw-01 remains the transit
point). | Rejected: quota increase (auto-rejected twice on student subs);
B1 downsizing (no B1 capacity in-region); deleting AquaTraceBridge (kept for
another project — instead MIGRATED to koreacentral, freeing 2 IC cores).
Your account hosts fw/app/db at 6/6; teammates host bkup/mgmt/restore-VM.

D-12 | 2026-12-13 | The fw-01 SUBNET NSG (nsg-edge) must carry an explicit
allow-transit rule (10.11.0.0/16 → 10.11.0.0/16, any port) or ALL forwarded
traffic is black-holed at the Azure fabric before nftables ever sees it.
Diagnosed via: app→db:5432 timeout + tcpdump on fw showing 0 packets +
nft deny counters at 0. Transit NVA pattern requires BOTH fabric-level
NIC ip-forwarding AND guest sysctl net.ipv4.ip_forward=1 (fw-bootstrap.sh
now sets both). | Rejected alternative: relying on NSG default rules.
nftables stays the sole policy layer; NSGs are transport gates only.

D-13 | 2026-12-13 | Ruleset gap fixed: added app→db:5432 allow (app = DMZ
analog, db = data zone per course zone model). The frozen plan ruleset had
no prod→prod path — the app could never reach its database. All other
plan rules unchanged.

D-14 | 2026-12-13 | Peer subscription is driven by the M1 account via
same-tenant RBAC (friend granted M1's user Contributor on their
subscription). | Rejected: service principal (student accounts cannot
register applications in the ITS tenant — "insufficient privileges");
Lighthouse (heavier than needed). Friend's contribution: one role
assignment + one az login; zero setup commands. Subscription IDs:
hub e47e2951 (fw/app/db at 6/6 cores), peer 39677d40 (bkup/mgmt at 4/6,
2 reserved for the per-drill restore VM).

D-15 | 2026-12-13 | WORM storage account lives on the hub subscription
(strrbhub), not a third account. | Rejected: hosting on a separate
subscription (isolation vs subscription-level compromise is outside the
attack cards — host compromise is what matters and the storage firewall
already denies prod). Network rules are cross-subscription either way
because mgmt-01 (the blob client) lives in the peer VNet.

D-16 | 2026-12-13 | Locked copy = container "worm-backups" with
version-level immutability (enabled at container creation, 30-day period).
Semantics validated on scratch containers (E-04): overwrite creates a new
version (old retained), delete removes only the current marker (version
data retained until expiry). Therefore RESTORE MUST SELECT BY VERSION ID,
never the "latest" pointer — the pointer is attacker-mutable. Policy state
is Unlocked until the witnessed lock ceremony before first real upload
(locks are irreversible; scratch validated first per plan). Container-level
immutability policy (non-versioning) rejected: overwrite slipped through
(HTTP 201, no version retention) — delete-only protection is insufficient.
Policy-set requires control-plane permission (immutabilityPolicies/write);
data-plane identity correctly cannot lock.

D-17 | 2026-12-15 | Bastion NSG allow-ssh-admin temporarily widened to
source '*' (was per-admin /32s) — Option 4, a TIME-BOXED build-sprint
concession because teammates' home/campus IPs churn. | EXPIRY: re-tighten
to the per-IP list BEFORE the demo/report freeze, and in any case by
2026-12-21. Mitigations verified at time of widening: sshd is key-only
(passwordauthentication no, permitemptypasswords no, kbdinteractive no);
port 22 only. Restore command (M1):
az network nsg rule update -g rrg-peer --nsg-name nsg-peer-edge \
  -n allow-ssh-admin --source-address-prefixes 103.94.191.170/32 103.94.191.172/32 182.8.99.40/32 114.12.16.251/32
Reconsider Option 1 (self-serve per-person RBAC + runbook) if churn
persists past the sprint.

D-18 | 2026-12-15 | WORM copy step authenticates from bkup-01 via its
MANAGED IDENTITY (Storage Blob Data Contributor scoped to strrbhub) as the
primary path; create-only SAS (sp=c) retained for the sas_check gate test
and as the alternate. Storage firewall: cross-sub VNet rules for BOTH peer
snet-mgmt and snet-backup (service endpoints on both). Verified from
bkup-01 itself (IMDS token -> container list -> HTTP 200). | Rejected:
SAS-in-config as sole mechanism (a secret file to manage when the VM
already has a perfectly scoped identity); routing copy through mgmt (breaks
the backup-zone self-sufficiency story). Merges with main's D-11..D-17.

D-19 | 2026-12-16 | Dashboard frontend = React, replacing the original Jinja
templates (issue #5, PRD §6.4). Flask serves the compiled React assets and
a read-only JSON API through Gunicorn over TLS on `mgmt-01:8443`; React
refreshes the four panels every 5 s and computes `MATCH` at render time by
comparing recorded alert text with the clause supplied by
`lib/policy_render.py`. Node.js is build-time only; committed build output
lives in `dash/static/`. | Rejected: Jinja server-rendered templates (issue
#5 design update; a 5 s fetch-polling React UI keeps the same local-file
dashboard contract without adding a backend state service).

D-20 | 2026-12-17 | At the project owner's request, Grafana replaces the
React dashboard. Flask remains a loopback-only, read-only JSON API, and the
existing puller and evaluator remain in place. Infinity compares alert and
policy strings server-side; this deviates from the original browser-side
MATCH requirement and must be disclosed. MFA for Grafana access is pending.

| D-21 | 2026-12-17 | **db-01 attack asymmetry accepted (Option B).** The
demo attacks BOTH watched trees, but db-01's watched tree holds only 3 dump
files: the shredder produces ~8 change events, correctly BELOW the frozen
P-5a threshold (200 files/10 min — hardcoded in `services/evaluator/__init__.py`,
deliberately not tunable). Rejected: growing a db decoy tree to trip the
threshold (cost + a fake-feeling demo the night before) and per-vm threshold
tuning (dishonest detector). Accepted framing: the db attack demonstrates
(1) dual-tree monitoring is live (change-rate stream carries both VMs),
(2) the evaluator is NOT a noise machine — 8 changes is indistinguishable
from an admin rotating dumps and correctly does not trip ransomware response,
(3) recovery still restores both trees from immutable backup regardless.
Found in E-21 finding 1; presented honestly in the demo narrative.
