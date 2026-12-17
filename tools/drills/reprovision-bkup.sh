#!/usr/bin/env bash
# reprovision-bkup.sh — E-17 institutionalized: bkup-01 death + rebuild
# (battle-tested in the live E-17 drill, 2026-12-17; see evidence/E-17).
#
# Closes the identity gap chain found during the drill:
#   - system-assigned identity DIES with the VM -> re-enable + re-grant
#     Storage Blob Data Contributor to the NEW principal
#   - mgmt-01's ansible key must be re-injected (fresh authorized_keys)
#   - the new SSH host key is cross-verified (control-plane == network)
#     before known_hosts trust; the script REFUSES on mismatch
#
# Post-rebuild steps NOT included here (see runbook D1/D2 and the drill
# checklist): bootstrap.yml, configure.yml, pinned-package pre-staging
# (bkup-01 has no apt-mirror egress by design), wrapper config facts
# (auth_mode=msi + container URL drop-in — E-20 lesson), pull remounts.
set -euo pipefail

PEER_SUB=39677d40-b6b8-4615-8a3e-bed00af30cfc
HUB_SUB=e47e2951-e971-4c5e-b4f9-a462b1ec79cf
STORAGE_SCOPE=/subscriptions/$HUB_SUB/resourceGroups/rrg/providers/Microsoft.Storage/storageAccounts/strrbhub
NIC=bkup-01VMNic
: "${MGMT_PUBKEY_FILE:?set MGMT_PUBKEY_FILE to a file holding the mgmt-01 PUBLIC key}"

[[ -f "$MGMT_PUBKEY_FILE" ]] || { echo "missing pubkey file"; exit 1; }
MGMT_PUBKEY=$(cat "$MGMT_PUBKEY_FILE")

echo "=== [T0] bkup-01 DEATH: $(date -u +%FT%TZ) ==="
read -r -p "This DELETES bkup-01 and its OS disk. Type 'yes' to proceed: " reply
[[ "$reply" == "yes" ]] || { echo "aborted"; exit 1; }
az account set --subscription $PEER_SUB
az vm delete -g rrg-peer -n bkup-01 --yes
az disk delete -g rrg-peer -n "$(az disk list -g rrg-peer --query "[?starts_with(name,'bkup-01_OsDisk')].name" -o tsv | head -1)" --yes

echo "=== [T1] recreate: fresh image, existing NIC (static 10.12.30.5) ==="
az vm create -g rrg-peer -n bkup-01 \
  --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_B2ats_v2 \
  --nics $NIC \
  --admin-username azureuser --ssh-key-values ~/.ssh/id_rsa.pub \
  -o none

echo "=== identity + RBAC re-grant ==="
NEW_PID=$(az vm show -g rrg-peer -n bkup-01 --query identity.principalId -o tsv)
az vm identity assign -g rrg-peer -n bkup-01 -o none || true
NEW_PID=$(az vm show -g rrg-peer -n bkup-01 --query identity.principalId -o tsv)
echo "new principal: $NEW_PID"
az account set --subscription $HUB_SUB
az role assignment create --assignee-object-id "$NEW_PID" \
  --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" --scope "$STORAGE_SCOPE" -o none
az role assignment list --scope "$STORAGE_SCOPE" \
  --query "[?principalId=='$NEW_PID'].roleDefinitionName" -o tsv

echo "=== mgmt-01 ansible key re-inject ==="
az account set --subscription $PEER_SUB
az vm run-command invoke -g rrg-peer -n bkup-01 --command-id RunShellScript \
  --scripts "echo '$MGMT_PUBKEY' >> /home/azureuser/.ssh/authorized_keys && chmod 600 /home/azureuser/.ssh/authorized_keys && wc -l /home/azureuser/.ssh/authorized_keys" \
  --query 'value[0].message' -o tsv | tr -d '\r' | grep -v "Enable succeeded"

echo "=== host-key cross-verification (refuse on mismatch) ==="
OAB=$(az vm run-command invoke -g rrg-peer -n bkup-01 --command-id RunShellScript \
  --scripts "cat /etc/ssh/ssh_host_ed25519_key.pub" \
  --query 'value[0].message' -o tsv | tr -d '\r' | grep ssh-ed25519 | awk '{print $2}')
SCAN=$(az vm run-command invoke -g rrg-peer -n mgmt-01 --command-id RunShellScript \
  --scripts "ssh-keyscan -t ed25519 10.12.30.5 2>/dev/null" \
  --query 'value[0].message' -o tsv | tr -d '\r' | grep ssh-ed25519 | awk '{print $3}')
[ -n "$OAB" ] && [ "$OAB" = "$SCAN" ] || { echo "HOST KEY MISMATCH — DO NOT PROCEED"; exit 2; }
echo "host key verified: ${OAB:0:24}..."

az vm run-command invoke -g rrg-peer -n mgmt-01 --command-id RunShellScript \
  --scripts "ssh-keygen -R 10.12.30.5 >/dev/null 2>&1; ssh-keyscan -t ed25519 10.12.30.5 2>/dev/null >> /home/azureuser/.ssh/known_hosts; grep -c '10.12.30.5' /home/azureuser/.ssh/known_hosts" \
  --query 'value[0].message' -o tsv | tr -d '\r' | grep -v "Enable succeeded"
ssh-keygen -R 10.12.30.5 >/dev/null 2>&1 || true
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new mgmt-01 \
  "ssh-keyscan -T 10 -t ed25519 10.12.30.5 >> /home/azureuser/.ssh/known_hosts 2>/dev/null; true" 2>/dev/null \
  || echo "NOTE: update laptop known_hosts when SSH access is next available"

echo "=== storage access from the NEW VM (with RBAC propagation retries) ==="
CODE=""
for i in 1 2 3 4 5; do
  CODE=$(az vm run-command invoke -g rrg-peer -n bkup-01 --command-id RunShellScript \
    --scripts 'bash -c "TOK=\$(curl -s -H Metadata:true \"http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https://storage.azure.com/\" | python3 -c \"import json,sys;print(json.load(sys.stdin)[\\\"access_token\\\"])\"); curl -s -o /dev/null -w \"%{http_code}\" -H \"Authorization: Bearer \$TOK\" -H \"x-ms-version: 2021-08-06\" \"https://strrbhub.blob.core.windows.net/worm-backups?restype=container&comp=list\""' \
    --query 'value[0].message' -o tsv | tr -d '\r' | grep -oE '[0-9]{3}' | head -1)
  echo "attempt $i: HTTP ${CODE:-none}"
  [ "${CODE:-}" = "200" ] && break
  sleep 20
done
[ "${CODE:-}" = "200" ] || { echo "STORAGE ACCESS FAILED"; exit 3; }

echo "=== [T2] rebuilt+verified: $(date -u +%FT%TZ) ==="
echo "NEXT (manual, in order — see runbook + E-20 lessons):"
echo "  1. bootstrap.yml --limit bkup-01"
echo "  2. pre-stage pinned packages (no apt egress by design):"
echo "     restic/sshfs .debs from mgmt-01 cache; azcopy tarball sha256 36c87584…"
echo "  3. create /etc/ssh/ssh_known_hosts (blockinfile needs the file to exist)"
echo "  4. mkdir -p /usr/local/lib/systemd/system (unit install target)"
echo "  5. configure.yml (full playbook: prod key deployment + pull units)"
echo "  6. wrapper config facts: auth_mode=msi + worm enabled AFTER lock check;"
echo "     RRB_WORM_CONTAINER_URL drop-in for worm-copy.service"
echo "  7. clear stale restic locks if abort debris: restic unlock both repos"
echo "  8. verify pull CONTENT: mount + find /mnt/pull/app-01 | wc -l  (E-20)"
