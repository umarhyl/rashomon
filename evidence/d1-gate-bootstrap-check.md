# D1 gate — bootstrap.yml `--check --diff` passes from mgmt-01

Status: **PASSED** (2026-12-16T14:35Z, recorded by M1 addressing PR #18 review
finding "D1 gate unevidenced")

This is the D1 gate log, not an E-event: it is an ops pre-flight required by
issue #7 ("until `ansible-playbook bootstrap.yml --check` passes"), not a demo
Act event, so it takes no E-REGISTER slot. E-17 remains reserved for the actual
bkup-01 rebuild drill run log.

## Provenance

- Control node: `mgmt-01` (10.12.90.5, rrg-peer), Ansible core 2.16.3.
- Tree: `/home/azureuser/rashomon-m6` on mgmt-01. All 7 Ansible files
  (`ansible.cfg`, `inventory.ini`, `group_vars/all.yml`, `bootstrap.yml`,
  `configure.yml`, `rebuild-bkup.yml`, `reset-rehearsal.yml`) verified
  SHA-256-identical to PR #18 head commit `44f47bf`
  (`feat(m6): add ansible playbooks, ops scripts, and runbook sync`,
  m6-ansible branch) before the run.
- `host_key_checking = True` in effect for the whole run (committed
  `ansible.cfg`, unmodified). Connectivity precheck `ansible prod:backup:mgmt
  -m ping` returned pong on app-01, db-01, bkup-01, mgmt-01.

## Command sequence (run as azureuser on mgmt-01)

```
cd /home/azureuser/rashomon-m6/ansible
ansible-playbook --syntax-check playbooks/bootstrap.yml     # rc=0
ansible prod:backup:mgmt -m ping                            # 4/4 pong
ansible-playbook --check --diff playbooks/bootstrap.yml     # rc=0
```

## Results

`--syntax-check`: `playbook: playbooks/bootstrap.yml`, rc=0.

`--check --diff` play recap (GATE_RC=0, zero failures):

```
app-01                     : ok=4    changed=0    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0
db-01                      : ok=4    changed=0    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0
bkup-01                    : ok=5    changed=2    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0
mgmt-01                    : ok=9    changed=4    unreachable=0    failed=0    skipped=0    rescued=0    ignored=0
```

Non-zero `changed` counts are the expected first-application diffs reported by
check mode: mgmt-01 chrony config (Azure default chrony.conf → the committed
no-listener config), mgmt-01 SSH hardening drop-in (`/etc/ssh/sshd_config.d/
00-rrb-hardening.conf` newly created, 7 lines), and their two handlers
scheduled for that host; bkup-01 base-package install diff. No task failed and
no host was unreachable; the `sshd -t` validation task returned ok.

## Gate verdict

D1 gate satisfied: `ansible-playbook --check --diff playbooks/bootstrap.yml`
passes from mgmt-01 with rc=0. Bootstrap has not been *applied* in this gate
(check mode only); applying it remains a deliberate ops decision per the
runbook, independent of this evidence.
