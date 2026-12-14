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

### Option B — just use the M1 workstation

The M1 machine's `az` is logged in with both subscriptions. All the
commands in this guide work from there unchanged. This is the simplest
default for infra work; only M6 (Ansible) genuinely needs per-person
setup, and that runs FROM mgmt-01 anyway.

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

### 3.1 One-time bastion setup (NOT DONE YET — do this first, once)

No VM has a public IP, so your laptop can't SSH anywhere directly. The
plan: give **mgmt-01** the only public IP; from there SSH to everything
else over the VNet (the `mgmt admin` nftables rule allows it — verified
in E-03).

```bash
# (hub-owner or anyone with rights) give mgmt-01 a public IP:
az network public-ip create -g rrg-peer -n mgmt-pip \
  --sku Standard --allocation-method Static
az network nic ip-config update -g rrg-peer --nic-name mgmt-01VMNic \
  -n ipconfigmgmt-01 --public-ip-address mgmt-pip
az network public-ip show -g rrg-peer -n mgmt-pip --query ipAddress -o tsv
```

The NSG on snet-mgmt (`allow-ssh-admin`) only admits your known admin IP(s)
— teammates must add theirs:

```bash
az network nsg rule update -g rrg-peer --nsg-name nsg-peer-edge \
  -n allow-ssh-admin \
  --source-address-prefixes <IP1>/32 <IP2>/32 <IP3>/32 ...   # cumulative list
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

### 3.3 Daily driving

```bash
ssh azureuser@<MGMT_PUBLIC_IP>          # onto the bastion

# from mgmt-01, by private IP:
ssh azureuser@10.11.99.5               # fw-01
ssh azureuser@10.11.10.5               # app-01
ssh azureuser@10.11.20.5               # db-01
ssh azureuser@10.12.30.5               # bkup-01
ssh azureuser@10.12.90.10              # restore-01 (start it first!)
```

Copy files in/out:

```bash
scp file azureuser@<MGMT_PUBLIC_IP>:~                     # laptop → bastion
scp file azureuser@10.11.10.5:~                           # bastion → app-01
# or tunnel port forwards for the dashboard:
ssh -L 8443:10.12.90.5:8443 azureuser@<MGMT_PUBLIC_IP>    # then https://localhost:8443
```

## 4. The access map (what talks to what)

```
laptop ──(SSH 22, admin IPs only)──▶ mgmt-01 (public IP, bastion)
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

## 5. Common tasks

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

- Bastion (public IP on mgmt-01) not yet created — §3.1 is the exact recipe.
- `ops/stop-all.sh` only covers hub VMs; extend with peer sub before relying on it.
- `nsg-internal/allow-mgmt-dash` (hub) still has the pre-split 10.11.90.0/24
  source prefix — widen to 10.12.90.0/24 if the dashboard is reached
  cross-subnet (SSH tunnel from bastion avoids the issue entirely).
- Teammate keys: only M1's key is installed anywhere; §3.2 to add yours.
