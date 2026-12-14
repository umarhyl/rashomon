# M1 — exact setup commands (reconstruction runbook)

Every command actually used to build the M1 infrastructure, in execution
order. Rerunning this document top-to-bottom on empty subscriptions
reproduces the deployed state. Environment-specific values are marked;
everything else is verbatim from the build session (2026-12-10 → 12-13).

Subscriptions:
- **HUB** = e47e2951-e971-4c5e-b4f9-a462b1ec79cf (M1 owner, hosts fw/app/db + storage)
- **PEER** = 39677d40-b6b8-4615-8a3e-bed00af30cfc (teammate, hosts bkup/mgmt/restore)

Switch between them at any time:
```bash
az account set --subscription e47e2951-e971-4c5e-b4f9-a462b1ec79cf   # HUB
az account set --subscription 39677d40-b6b8-4615-8a3e-bed00af30cfc   # PEER
```

---

## 1. HUB — network foundation

```bash
az group create -n rrg -l indonesiacentral

az network vnet create -g rrg -n rvnet \
  --address-prefix 10.11.0.0/16 \
  --subnet-name snet-fw --subnet-prefix 10.11.99.0/24

az network vnet subnet create -g rrg --vnet-name rvnet -n snet-app  --address-prefix 10.11.10.0/24
az network vnet subnet create -g rrg --vnet-name rvnet -n snet-db   --address-prefix 10.11.20.0/24
az network vnet subnet create -g rrg --vnet-name rvnet -n snet-backup --address-prefix 10.11.30.0/24
az network vnet subnet create -g rrg --vnet-name rvnet -n snet-mgmt --address-prefix 10.11.90.0/24
```

(`snet-backup` exists in the hub address plan but holds no VMs — the backup
zone lives in the PEER VNet after the quota split, D-11. Kept for addressing
consistency with the master plan.)

## 2. HUB — NSGs

```bash
az network nsg create -g rrg -n nsg-edge
az network nsg create -g rrg -n nsg-internal

# SSH from the admin workstation ONLY (replace with your real public IP)
az network nsg rule create -g rrg --nsg-name nsg-edge -n allow-ssh-from-admin \
  --priority 100 --source-address-prefixes <ADMIN_PUBLIC_IP>/32 \
  --destination-port-ranges 22 --access Allow --protocol Tcp

# THE transit rule (D-12 — without this, ALL forwarded traffic is
# black-holed at the Azure fabric before nftables sees it):
az network nsg rule create -g rrg --nsg-name nsg-edge -n allow-transit-through-fw \
  --priority 200 \
  --source-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-port-ranges '*' --access Allow --protocol '*'

az network nsg rule create -g rrg --nsg-name nsg-edge -n default-deny \
  --priority 4096 --source-address-prefixes '*' --destination-port-ranges '*' \
  --access Deny --protocol '*'

az network nsg rule create -g rrg --nsg-name nsg-internal -n allow-ssh-intra-vnet \
  --priority 100 --source-address-prefixes VirtualNetwork \
  --destination-port-ranges 22 --access Allow --protocol Tcp

# Dashboard 8443 from mgmt zone (NOTE: source prefix predates the D-11
# split — mgmt-01 now lives at 10.12.90.5 in the PEER VNet; M2 must widen
# this to 10.12.90.0/24 or access goes via SSH tunnel anyway):
az network nsg rule create -g rrg --nsg-name nsg-internal -n allow-mgmt-dash \
  --priority 110 --source-address-prefixes 10.11.90.0/24 \
  --destination-port-ranges 8443 --access Allow --protocol Tcp

# app -> db, port only (D-13):
az network nsg rule create -g rrg --nsg-name nsg-internal -n allow-app-to-db-5432 \
  --priority 120 --source-address-prefixes 10.11.10.5/32 \
  --destination-address-prefixes 10.11.20.5/32 \
  --destination-port-ranges 5432 --access Allow --protocol Tcp

az network vnet subnet update -g rrg --vnet-name rvnet -n snet-fw   --network-security-group nsg-edge
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-mgmt --network-security-group nsg-edge
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-app  --network-security-group nsg-internal
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-db   --network-security-group nsg-internal
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-backup --network-security-group nsg-internal
```

## 3. HUB — UDR (everything transits fw-01)

```bash
az network route-table create -g rrg -n udr-via-fw

az network route-table route create -g rrg --route-table-name udr-via-fw \
  -n to-vnet-via-fw --address-prefix 10.11.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

# added later for the peer side (D-11):
az network route-table route create -g rrg --route-table-name udr-via-fw \
  -n to-peer-via-fw --address-prefix 10.12.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

az network vnet subnet update -g rrg --vnet-name rvnet -n snet-app    --route-table udr-via-fw
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-db     --route-table udr-via-fw
az network vnet subnet update -g rrg --vnet-name rvnet -n snet-backup --route-table udr-via-fw
```

## 4. HUB — VMs

```bash
az vm create -g rrg -n fw-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2ats_v2 \
  --vnet-name rvnet --subnet snet-fw --private-ip-address 10.11.99.5 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""

az vm create -g rrg -n app-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2s_v2 \
  --vnet-name rvnet --subnet snet-app --private-ip-address 10.11.10.5 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""

az vm create -g rrg -n db-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2s_v2 \
  --vnet-name rvnet --subnet snet-db --private-ip-address 10.11.20.5 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""
```

(All 2-core sizes because B1-series had zero capacity in indonesiacentral
during the build window, and regional quota is 6 — see §9 quota saga.)

## 5. HUB — fw-01 forwarding (BOTH halves are required)

```bash
# fabric half:
az network nic update -g rrg -n fw-01VMNic --ip-forwarding true

# guest half — deployed via ansible/fw-bootstrap.sh (run-command below),
# which writes /etc/sysctl.d/99-fwd.conf + nftables.conf and enables the service
```

## 6. HUB — nftables bootstrap on fw-01

No VM has a public IP, so guest config goes through the ARM agent:

```bash
az vm run-command invoke -g rrg -n fw-01 \
  --command-id RunShellScript --scripts @ansible/fw-bootstrap.sh
```

`ansible/fw-bootstrap.sh` (in repo) deploys `/etc/lab/fw/nftables.conf`
(zone named-sets incl. peer prefixes, policy drop, ct established, mgmt
admin, backup pull 10.12.30.5→prod:22, app→db:5432, logged prod→bkup deny —
**no port 873 anywhere**), installs nftables/tcpdump/netcat, and sets
`net.ipv4.ip_forward = 1`.

Live verification of what loaded:
```bash
az vm run-command invoke -g rrg -n fw-01 --command-id RunShellScript \
  --scripts "sudo nft list chain inet fw forward; cat /proc/sys/net/ipv4/ip_forward"
```

## 7. PEER — foundation (run in PEER subscription)

Fresh student subscriptions need provider registration first (silent
failures otherwise — usage APIs return empty, writes fail):

```bash
az provider register -n Microsoft.Compute
az provider register -n Microsoft.Network
az provider register -n Microsoft.Storage    # needed before storage account create
# poll until Registered:
az provider show -n Microsoft.Compute --query registrationState -o tsv
```

```bash
az group create -n rrg-peer -l indonesiacentral

az network vnet create -g rrg-peer -n rrvnet-peer \
  --address-prefix 10.12.0.0/16 \
  --subnet-name snet-backup --subnet-prefix 10.12.30.0/24

az network vnet subnet create -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --address-prefix 10.12.90.0/24
```

## 8. PEER — NSGs + UDRs

```bash
az network nsg create -g rrg-peer -n nsg-peer-edge

az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge -n allow-ssh-admin \
  --priority 100 --source-address-prefixes <ADMIN_PUBLIC_IP>/32 \
  --destination-port-ranges 22 --access Allow --protocol Tcp

az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge -n allow-dash-8443 \
  --priority 110 --source-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-port-ranges 8443 --access Allow --protocol Tcp

az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge -n allow-transit \
  --priority 200 \
  --source-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-port-ranges '*' --access Allow --protocol '*'

az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge -n default-deny \
  --priority 4096 --source-address-prefixes '*' --destination-port-ranges '*' \
  --access Deny --protocol '*'

az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-backup --network-security-group nsg-peer-edge
az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --network-security-group nsg-peer-edge
```

```bash
az network route-table create -g rrg-peer -n udr-via-fw-peer

# to hub (incl. fw-01 itself):
az network route-table route create -g rrg-peer --route-table-name udr-via-fw-peer \
  -n to-hub --address-prefix 10.11.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

# intra-peer traffic ALSO transits fw-01 (symmetric routing — avoids the
# asymmetric-return trap with stateful nftables):
az network route-table route create -g rrg-peer --route-table-name udr-via-fw-peer \
  -n intra-peer --address-prefix 10.12.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-backup --route-table udr-via-fw-peer
az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --route-table udr-via-fw-peer
```

## 9. PEER — VMs (+ the quota saga)

```bash
az vm create -g rrg-peer -n bkup-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2ats_v2 \
  --vnet-name rrvnet-peer --subnet snet-backup --private-ip-address 10.12.30.5 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""

az vm create -g rrg-peer -n mgmt-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2ats_v2 \
  --vnet-name rrvnet-peer --subnet snet-mgmt --private-ip-address 10.12.90.5 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""

az vm create -g rrg-peer -n restore-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2ats_v2 \
  --vnet-name rrvnet-peer --subnet snet-mgmt --private-ip-address 10.12.90.10 \
  --admin-username azureuser --generate-ssh-keys --public-ip-address ""
az vm deallocate -g rrg-peer -n restore-01    # pre-created, parked per issue #2
```

Quota saga (why the split exists — D-11): student subs get 6 regional vCPUs
per region; self-serve increases were **rejected twice** via
`Microsoft.Quota` PUT on
`.../Microsoft.Compute/locations/indonesiacentral/providers/Microsoft.Quota/quotas/cores`;
B1-family had zero capacity in-region; a deallocated VM still counts toward
quota. Resolution: migrate the co-tenant AquaTraceBridge VM to koreacentral
(freed 2 hub cores for db-01) + split the topology across two subs.

## 10. Peering (both directions, forwarded traffic MANDATORY)

```bash
# PEER side first:
az network vnet peering create -g rrg-peer -n peer-to-hub \
  --vnet-name rrvnet-peer \
  --remote-vnet /subscriptions/e47e2951-e971-4c5e-b4f9-a462b1ec79cf/resourceGroups/rrg/providers/Microsoft.Network/virtualNetworks/rvnet \
  --allow-vnet-access --allow-forwarded-traffic

# HUB side (completes the pair; state flips to Connected):
az network vnet peering create -g rrg -n peer-to-friend \
  --vnet-name rvnet \
  --remote-vnet /subscriptions/39677d40-b6b8-4615-8a3e-bed00af30cfc/resourceGroups/rrg-peer/providers/Microsoft.Network/virtualNetworks/rrvnet-peer \
  --allow-vnet-access --allow-forwarded-traffic

az network vnet peering show -g rrg -n peer-to-friend --vnet-name rvnet \
  --query peeringState -o tsv    # expect: Connected
```

Cross-subscription control of the PEER side was enabled by the teammate
granting the M1 user Contributor via ONE command in their tenant
(D-14 — service principals are blocked for students: app registration
requires directory permissions):

```bash
# run ONCE by the teammate:
az role assignment create \
  --assignee-object-id <M1_USER_OBJECT_ID> --assignee-principal-type User \
  --role Contributor \
  --scope /subscriptions/39677d40-b6b8-4615-8a3e-bed00af30cfc
```

## 11. Storage — WORM locked copy (HUB subscription)

```bash
az storage account create -g rrg -n strrbhub -l indonesiacentral \
  --sku Standard_LRS --allow-shared-key-access false

az storage account update -g rrg -n strrbhub --default-action Deny --bypass None

# cross-subscription VNet rule — the ONLY network allowed (peer's snet-mgmt):
az storage account network-rule add -g rrg --account-name strrbhub \
  --subnet /subscriptions/39677d40-b6b8-4615-8a3e-bed00af30cfc/resourceGroups/rrg-peer/providers/Microsoft.Network/virtualNetworks/rrvnet-peer/subnets/snet-mgmt
```

Service endpoint on the peer mgmt subnet (VNet rules require it; prod
subnets stay endpoint-free per the plan):
```bash
az network vnet subnet update --subscription 39677d40-... -g rrg-peer \
  --vnet-name rrvnet-peer -n snet-mgmt --service-endpoints Microsoft.Storage
```

mgmt-01 identity + least-privilege data-plane role (P-3 pattern):
```bash
az vm identity assign -g rrg-peer -n mgmt-01
# -> principalId, then on HUB sub:
az role assignment create \
  --assignee-object-id <MGMT_01_PRINCIPAL_ID> --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" \
  --scope /subscriptions/e47e2951-.../resourceGroups/rrg/providers/Microsoft.Storage/storageAccounts/strrbhub
```

WORM container — version-level immutability (container-level was rejected:
overwrite bypasses it — D-16). Scratch-validated FIRST with a 1-day policy
(`ansible/worm-scratch-test.sh`), then production:

```bash
az rest --method PUT --uri "https://management.azure.com/subscriptions/e47e2951-.../resourceGroups/rrg/providers/Microsoft.Storage/storageAccounts/strrbhub/blobServices/default/containers/worm-backups?api-version=2023-01-01" \
  --body '{"properties":{"immutableStorageWithVersioning": {"enabled": true}}}'

az rest --method PUT --uri "https://management.azure.com/subscriptions/e47e2951-.../resourceGroups/rrg/providers/Microsoft.Storage/storageAccounts/strrbhub/blobServices/default/containers/worm-backups/immutabilityPolicies/default?api-version=2023-01-01" \
  --body '{"properties":{"immutabilityPeriodSinceCreationInDays": 30, "allowProtectedAppendWrites": false, "allowProtectedAppendWritesAll": false}}'
# -> state: Unlocked (flip to Locked at the witnessed ceremony before first
#    real backup; locks are IRREVERSIBLE)
```

Note: setting the policy is a CONTROL-plane action
(`immutabilityPolicies/write`); the data-plane identity correctly cannot.

## 12. Snapshot checkpoints

```bash
# HUB sub:
for vm in fw-01 app-01 db-01; do
  disk=$(az vm show -g rrg -n $vm --query "storageProfile.osDisk.name" -o tsv)
  az snapshot create -g rrg -n "$vm-g1-checkpoint" --source "$disk"
done
# PEER sub: same loop with rrg-peer for bkup-01 mgmt-01
```

## 13. Verification matrix (the G1 proof)

All from VMs via `az vm run-command invoke ... --scripts "..."` (no public
IPs anywhere; `bash -c 'echo > /dev/tcp/IP/PORT'` as the probe):

| Probe | Expected | Meaning |
|---|---|---|
| app-01 → 10.11.20.5:5432 | Connection **refused** (fast) | transit + nft allow + NSG allow + db RST |
| app-01 → 10.11.20.5:22 | **timeout** | nft policy drop |
| app-01 → 10.12.30.5:22 | **timeout** + fw deny counter++ | S4 path, cross-subscription |
| mgmt-01 → 10.11.10.5:22 | **open** | mgmt admin rule |
| bkup-01 → 10.11.10.5:22 / :5432... only :22 | **:22 open** | crown-jewel allow (sshfs rides 22) |
| bkup-01 → 10.11.10.5:873 | **timeout** | 873 purged, verified from backup zone |
| WORM overwrite + marker-delete | versions **retained** | E-04/E-05 |

## 14. Debugging notes (what the failures taught us)

1. `az vm create` returning `{"name": null}` + "content already consumed" =
   the CLI bug that MASKS the real error — always re-run with `--debug | grep -iE "quota|error"`.
2. `ip route` inside a guest CANNOT verify UDRs — Azure route tables apply
   at the fabric. Use `az network nic show-effective-route-table`.
3. Transit black-hole diagnosis ladder: probe timeouts → nft counters still
   0 → tcpdump on fw shows 0 packets (run it in the FOREGROUND of one
   run-command, concurrent second run-command fires the probe — backgrounded
   processes die with the run-command session) → NSG transit rule missing.
4. Effective-route "Invalid" on the Default/VnetLocal entry is NORMAL — it
   means the UDR overrides it. The Active same-prefix entry is your UDR.
5. `az vm run-command` conflicts if a previous invocation is still running
   (~2-10 min with slow apt) — wait it out; also why fw-bootstrap now avoids
   apt where possible.

## Known follow-ups (not bugs, tracked)

- `nsg-internal/allow-mgmt-dash` source prefix predates the D-11 split —
  widen to 10.12.90.0/24 in M2 (or rely on SSH-tunnel access only).
- Scratch/scratch2 containers deletable after 2026-12-14 (1-day policies).
- WORM lock ceremony before first real backup (human step by design).
- stop-all.sh must be extended with the PEER subscription's VMs.
