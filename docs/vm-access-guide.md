# Controlling the Rashomon VMs — a teammate's guide

Two supported paths to run commands on any VM:

1. **`az vm run-command`** — works from anywhere with the Azure CLI, no
   network path needed, goes through the ARM agent on each VM. Best for
   bootstrap, troubleshooting, and when SSH isn't set up yet.
2. **Intra-VNet SSH via mgmt-01** — normal interactive SSH. Requires the
   bastion setup (one-time) and your personal SSH key. Best for daily work.

Everything else (nftables on fw-01, the zone model) is already deployed —
you're just accessing machines that exist. Read §1 for access rights,
§2-3 for the two paths, §4 for the access map, §5 for common tasks.

## 1. One-time Azure CLI access setup

The team drives BOTH subscriptions (hub + peer) through the M1 account's
login. If you're on the M1 machine, it's already set up. If you're on your
own laptop, you need your own access:

### Option A — your own az login (view-only, plus what RBAC grants you)

```bash
az login           # browser flow with your ITS account
```

The teammate who owns the peer subscription granted the M1 user
Contributor there (D-14). For YOUR user to manage resources, the hub
owner must grant you a role (once, in their terminal):

```bash
# run by hub owner, once per teammate:
az role assignment create \
  --assignee-object-id <YOUR_OBJECT_ID> --assignee-principal-type User \
  --role Contributor \
  --scope /subscriptions/e47e2951-e971-4c5e-b4f9-a462b1ec79cf
# (and/or the peer sub scope for 39677d40-...)
```

Find your object ID with: `az ad signed-in-user show --query id -o tsv`

### Option B — coordinate through the M1 owner's laptop

The M1 owner's **laptop** (not a VM — "M1" is the infra workstream/role)
has `az` logged in with both subscriptions already. All the commands in
this guide work from there unchanged, so for infra work you can pair with
them instead of setting up your own credentials. Only M6 (Ansible) needs
per-person setup, and that runs FROM mgmt-01 anyway.

## 2. Path 1 — az vm run-command (no network, no SSH key)

Works from anywhere, on any VM, through the Azure agent. This is how the
entire M1 build was driven.

```bash
# HUB VMs (fw-01, app-01, db-01):
az vm run-command invoke -g rrg -n <VM> --command-id RunShellScript \
  --scripts "your shell command here"

# PEER VMs (bkup-01, mgmt-01, restore-01):
az vm run-command invoke -g rrg-peer -n <VM> --command-id RunShellScript \
  --scripts "your shell command here" \
  --query "value[0].message" -o tsv
```

Run a whole script file (path is on YOUR machine):

```bash
az vm run-command invoke -g rrg -n fw-01 --command-id RunShellScript \
  --scripts @ansible/fw-bootstrap.sh
```

### Gotchas we already paid for (read once, save an hour)

- **Output tail**: add `--query "value[0].message" -o tsv` or you get a
  JSON blob. Even then, long output gets truncated — write to a file on
  the VM and `cat` it in a second call if needed.
- **One at a time per VM**: a second invoke while one is running →
  `(Conflict) Run command extension execution is in progress`. Wait it out
  (can be 2-10 min if the script runs apt). Poll with a trivial
  `--scripts "echo alive"` until it stops returning Conflict.
- **Background processes die** with the session: `tcpdump ... &` in a
  run-command gives you an empty capture. To capture while another command
  fires, run the capture in the FOREGROUND of one invoke (with `timeout`)
  and fire the probe from a second VM concurrently.
- **Runs as root** (sudo is available; scripts land in
  `/var/lib/waagent/run-command/download/`).
- **Apt can be slow/flaky** on fresh VMs (azure mirror hiccups) — retry once.
- **No public IP needed** — that's the point. Works on deallocated VMs? NO —
  VM must be running (the agent lives in the guest).

## 3. Path 2 — SSH via mgmt-01 (the bastion pattern)

### 3.1 Bastion setup — DONE (2026-12-14)

mgmt-01 has the project's only public IP: **70.153.186.33** (`mgmt-pip`,
Standard/static). The NSG on snet-mgmt (`allow-ssh-admin`) admits SSH from
the registered admin IPs only. The master private key is installed on
mgmt-01 (`~/.ssh/id_rsa`, 0600) so the bastion can hop to every VM —
verified working to fw-01, app-01, db-01, bkup-01 (restore-01 answers once
started; it stays deallocated between drills).

What was run (already done — for reference/rebuilds):

```bash
az network public-ip create -g rrg-peer -n mgmt-pip \
  --sku Standard --allocation-method Static
az network nic ip-config update -g rrg-peer --nic-name mgmt-01VMNic \
  -n ipconfigmgmt-01 --public-ip-address mgmt-pip

# private key onto the bastion (the piece run-command-created VMs lack —
# they share the PUBLIC key; the bastion needs the private half to hop):
# from the laptop:
scp ~/.ssh/id_rsa azureuser@70.153.186.33:/tmp/id_rsa
ssh azureuser@70.153.186.33 'install -m 600 /tmp/id_rsa ~/.ssh/id_rsa && rm /tmp/id_rsa'
```

Teammates still need their admin IP registered (cumulative list — hub/peer
owner runs):

```bash
az network nsg rule update -g rrg-peer --nsg-name nsg-peer-edge \
  -n allow-ssh-admin \
  --source-address-prefixes <IP1>/32 <IP2>/32 <IP3>/32 ...
```

### 3.2 Your personal key

Every VM's `azureuser` currently has exactly ONE authorized key (the M1
workstation's). Add yours via run-command (once per VM, or let M6's
Ansible do it properly later):

```bash
# from your laptop: print your public key, then:
az vm run-command invoke -g rrg-peer -n mgmt-01 --command-id RunShellScript \
  --scripts "echo '<YOUR_PUBLIC_KEY>' >> /home/azureuser/.ssh/authorized_keys"
# (repeat per VM: rrg for fw/app/db, rrg-peer for bkup/mgmt/restore)
```

### 3.3 Daily driving — the ssh-config way (recommended)

Create `~/.ssh/config` on YOUR laptop. One explicit Host block per machine
— do NOT merge them into a multi-host pattern with separate HostName
lines (the HostName only binds to the last pattern; other aliases fall
back to being treated as literal DNS names, which the bastion cannot
resolve: "Temporary failure in name resolution"). Also: command-line `-i`
does NOT apply to the ProxyJump hop — config-file IdentityFile does, so
the config is the only form that works with jumps:

```
Host rrb-bastion
    HostName 70.153.186.33
    User azureuser
    IdentityFile ~/.ssh/rashomon        # your key, adjust the filename

Host rrb-app
    HostName 10.11.10.5
    User azureuser
    IdentityFile ~/.ssh/rashomon
    ProxyJump rrb-bastion

Host rrb-db
    HostName 10.11.20.5
    User azureuser
    IdentityFile ~/.ssh/rashomon
    ProxyJump rrb-bastion

Host rrb-bkup
    HostName 10.12.30.5
    User azureuser
    IdentityFile ~/.ssh/rashomon
    ProxyJump rrb-bastion

Host rrb-mgmt
    HostName 10.12.90.5
    User azureuser
    IdentityFile ~/.ssh/rashomon
    ProxyJump rrb-bastion

Host rrb-restore
    HostName 10.12.90.10
    User azureuser
    IdentityFile ~/.ssh/rashomon
    ProxyJump rrb-bastion
```

(Only keep the hosts M1 registered your key for. `ssh-add` your key once
per session so the passphrase isn't re-prompted per hop.)

Then it's just:

```bash
ssh rrb-bkup                             # laptop → bastion → bkup-01
scp myfile rrb-bkup:~
ssh -L 8443:rrb-mgmt:8443 rrb-bastion    # dashboard tunnel
```

### 3.4 Direct form (no ssh-config)

```bash
ssh azureuser@70.153.186.33              # onto the bastion only
# from mgmt-01, hop by private IP:
ssh azureuser@10.11.10.5                 # app-01 (etc.)
scp file azureuser@10.11.10.5:~          # bastion → app-01
```

## 4. The access map (what talks to what)

```
laptop ──(SSH 22, admin IPs only)──▶ mgmt-01 (70.153.186.33, bastion)
mgmt-01 ──(SSH 22, "mgmt admin" rule)──▶ every VM
bkup-01 ──(SSH 22 to prod only, "backup pull")──▶ app-01, db-01
app-01 ──(5432 only)──▶ db-01
anything else ──DROPPED + LOGGED──▶ (fw PROD->BKUP DENY counter)
```

- Every VM runs plain Ubuntu 24.04, user `azureuser`.
- `az vm run-command` ignores all of this (goes via ARM) — that's why
  it's the recovery path when you firewall yourself out.
- **restore-01 is deallocated** — start with
  `az vm start -g rrg-peer -n restore-01`, deallocate again when done.

## 5. Access policy (who may touch what)

Not everyone gets everything — per-VM ownership mirrors the workstreams:

| Member | VMs (SSH via bastion) | Why |
|---|---|---|
| **M1** | ALL (incl. **fw-01 exclusively**) | built the infra; snapshots, stop-all, quota/ops |
| **M2** | app-01, db-01, bkup-01 | sftp-pull accounts, sshfs bridge, restic repos, worm-copy |
| **M3** | app-01, db-01 (sensor), mgmt-01 (evaluator + pollers), **bkup-01 (shared w/ M2 — abort seam)** | detection software; abort integration is co-owned with M2 (docs/abort.md) |
| **M4** | mgmt-01, restore-01 (start per drill) | dashboard, restore.sh, timed drills |
| **M5** | read-mostly (evidence capture; poking for oral prep OK) | report + traceability |
| **M6** | from mgmt-01 only | Ansible control node lives there |

Rules:

1. **fw-01 is M1-only.** One bad rule edit black-holes the whole topology
   (paid for in D-12). Changes go through the committed
   `ansible/fw-bootstrap.sh`, not ad-hoc `nft` commands — that also keeps
   the runtime manifest honest.
2. **The master key is a bootstrap credential, not the end state.** Today
   every VM trusts ONE key (M1's, now also on mgmt-01 for hopping) — that
   is the build-phase compromise. As M2 builds the real service accounts
   (sftp-pull, backup identity), each gets its own least-privilege key, and
   the master becomes humans-only.
3. Everyone above authenticates as `azureuser` with their personal key
   (§3.2). Nobody shares login credentials; the git-log rule applies to
   VM access too — your name, your actions.

## 6. Common tasks

```bash
# state of everything:
az account set --subscription e47e2951-971-4c5e-b4f9-a462b1ec79cf; az vm list -g rrg -d -o table
az account set --subscription 39677d40-b6b8-4615-8a3e-bed00af30cfc; az vm list -g rrg-peer -d -o table

# start / deallocate (NEVER use in-VM shutdown for cost!):
az vm start       -g <rg> -n <vm>
az vm deallocate  -g <rg> -n <vm>

# see firewall drops (the S4 evidence):
az vm run-command invoke -g rrg -n fw-01 --command-id RunShellScript \
  --scripts "sudo nft list chain inet fw forward" --query "value[0].message" -o tsv

# see what rule dropped a packet: journalctl on fw-01:
... --scripts "sudo journalctl -k | grep 'PROD->BKUP' | tail -5" ...

# deallocate everything at session end:
bash ops/stop-all.sh            # (hub VMs; peer VMs: see known follow-ups)
```

## Known follow-ups

- ~~Bastion (public IP on mgmt-01) not yet created~~ **DONE** — see §3.1.
- `ops/stop-all.sh` only covers hub VMs; extend with peer sub before relying on it.
- `nsg-internal/allow-mgmt-dash` (hub) still has the pre-split 10.11.90.0/24
  source prefix — widen to 10.12.90.0/24 if the dashboard is reached
  cross-subnet (SSH tunnel from bastion avoids the issue entirely).
- Teammate keys: only M1's key is installed anywhere; §3.2 to add yours.
- Bastion cost note: `mgmt-pip` (Standard SKU) bills ~USD 0.005/hr
  (~USD 3.6/month) while attached — attach/detach it if the project pauses
  long, or accept it as the price of convenient access.
- Master private key now lives on mgmt-01 (by design — it's the hop
  credential). Real service accounts (M2's sftp-pull etc.) get their own
  least-privilege keys; the master stays for humans only.
