# Bare-minimum Azure setup — teammate subscription (bkup + mgmt)

Goal: bring `bkup-01` and `mgmt-01` up on **your** Azure for Students account
and peer it with our hub VNet so everything routes through `fw-01`.
Restore VM is skipped for now (created per-drill later — keep 2 cores free).

Expected cost: **USD 0 compute** — both VMs are B2ats v2 (free 750 h/month
tier) if you deallocate when not working. Disks ~USD 1–2/month each.

## 0. Prereqs (5 min)

```bash
# install az if needed, then:
az login
az account show --query "{sub:name, id:id}" -o tsv   # send me the subscription ID

# quota check — you need 4 free cores in indonesiacentral:
az vm list-usage --location indonesiacentral -o table | grep "Total Regional"
az vm list -d -o table    # make sure no leftover VMs eating quota
```

> If a leftover VM exists: **deallocate is not enough** (quota stays
> counted). It must be deleted, or migrated to another region like we did.

## 1. Resource group + VNet + subnets

```bash
az group create -n rrg-peer -l indonesiacentral

az network vnet create -g rrg-peer -n rrvnet-peer \
  --address-prefix 10.12.0.0/16 \
  --subnet-name snet-backup --subnet-prefix 10.12.30.0/24

az network vnet subnet create -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --address-prefix 10.12.90.0/24
```

## 2. NSGs (same model as hub side)

```bash
az network nsg create -g rrg-peer -n nsg-peer-edge

# SSH to mgmt-01 from our admin IPs (replace the second IP with yours):
az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge \
  -n allow-ssh-admin --priority 100 \
  --source-address-prefixes 103.94.191.170/32 <YOUR_HOME_IP>/32 \
  --destination-port-ranges 22 --access Allow --protocol Tcp

# CRITICAL — transit through fw-01 (same lesson as hub side, D-12):
az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge \
  -n allow-transit --priority 200 \
  --source-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-address-prefixes 10.11.0.0/16 10.12.0.0/16 \
  --destination-port-ranges '*' --access Allow --protocol '*'

az network nsg rule create -g rrg-peer --nsg-name nsg-peer-edge \
  -n default-deny --priority 4096 \
  --source-address-prefixes '*' --destination-port-ranges '*' \
  --access Deny --protocol '*'

az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-backup --network-security-group nsg-peer-edge
az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --network-security-group nsg-peer-edge
```

## 3. UDRs — everything transits fw-01 (10.11.99.5)

```bash
az network route-table create -g rrg-peer -n udr-via-fw-peer

# to the hub VNet (incl. fw-01 itself):
az network route-table route create -g rrg-peer \
  --route-table-name udr-via-fw-peer -n to-hub \
  --address-prefix 10.11.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

# intra-peer-VNet traffic ALSO transits fw-01 (keeps the model symmetric,
# avoids the asymmetric-routing trap):
az network route-table route create -g rrg-peer \
  --route-table-name udr-via-fw-peer -n intra-peer \
  --address-prefix 10.12.0.0/16 \
  --next-hop-type VirtualAppliance --next-hop-ip-address 10.11.99.5

az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-backup --route-table udr-via-fw-peer
az network vnet subnet update -g rrg-peer --vnet-name rrvnet-peer \
  -n snet-mgmt --route-table udr-via-fw-peer
```

## 4. VMs

```bash
az vm create -g rrg-peer -n bkup-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest \
  --size Standard_B2ats_v2 \
  --vnet-name rrvnet-peer --subnet snet-backup \
  --private-ip-address 10.12.30.5 \
  --admin-username azureuser --generate-ssh-keys \
  --public-ip-address ""

az vm create -g rrg-peer -n mgmt-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest \
  --size Standard_B2ats_v2 \
  --vnet-name rrvnet-peer --subnet snet-mgmt \
  --private-ip-address 10.12.90.5 \
  --admin-username azureuser --generate-ssh-keys \
  --public-ip-address ""
```

(Keep the 2 remaining cores for the per-drill restore VM later.)

## 5. Peering — your side

```bash
# hub VNet resource id (filled in by the hub side):
HUB_VNET=/subscriptions/<HUB_SUB_ID>/resourceGroups/rrg/providers/Microsoft.Network/virtualNetworks/rvnet

az network vnet peering create -g rrg-peer -n peer-to-hub \
  --vnet-name rrvnet-peer --remote-vnet "$HUB_VNET" \
  --allow-vnet-access --allow-forwarded-traffic
```

`--allow-forwarded-traffic` is **mandatory** (NVA transit) — without it
Azure silently drops packets carrying the other side's IPs.
The hub side creates the matching peering back to you (done by M1).

## 6. Done — send back to the hub side

Tell the M1 owner (me) these two values:
1. your **subscription ID**
2. confirm both VMs show `10.12.30.5` / `10.12.90.5` via:
   `az vm list -d --query "[].{name:name, private:privateIps}" -o table`

Then I complete, on the hub subscription: reverse peering, widen the hub
transit NSG rule to cover 10.12.0.0/16, add `10.12.30.0/24` to nftables
`zone_bkup` + `10.12.90.0/24` to `zone_mgmt`, add the 10.12 UDR route on
hub subnets, and re-run the G1 transit tests with the new prefixes.

## Known gotchas (we hit all of these on the hub side)

- **Deallocated ≠ free quota.** Old VMs must be deleted/migrated.
- **NVA transit dies silently** without: NSG transit allow (step 2),
  `--allow-forwarded-traffic` (step 5), NIC IP forwarding on fw-01
  (hub side, already done), and guest sysctl on fw-01 (already done).
- **One direction only is not enough.** Peering + UDR must be symmetric,
  or the stateful nftables drops the return traffic.
- Don't shutdown VMs from inside the OS and expect billing to stop —
  deallocate via portal/CLI only.
