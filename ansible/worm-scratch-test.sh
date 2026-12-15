#!/usr/bin/env bash
# WORM scratch validation v2 — container-level immutability via policy headers.
set -uo pipefail

az login --identity >/dev/null 2>&1
az account set --subscription e47e2951-e971-4c5e-b4f9-a462b1ec79cf >/dev/null 2>&1
TOKEN=$(az account get-access-token --resource https://storage.azure.com --query accessToken -o tsv)
ACCT="https://strrbhub.blob.core.windows.net"
VER="x-ms-version: 2023-11-03"

echo "=== 1. set container-level 1-day policy (Unlocked) ==="
curl -sS -X PUT -H "Authorization: Bearer $TOKEN" -H "$VER" \
  -H "x-ms-immutability-policy-mode: Unlocked" -H "x-ms-immutability-policy-period: 1" \
  -H "Content-Length: 0" \
  "$ACCT/scratch?comp=immutabilityPolicies" -w "\nHTTP %{http_code}\n" 2>&1 | tail -2

echo "=== 2. try OVERWRITE a.txt (expect DENIED 409) ==="
curl -sS -X PUT -H "Authorization: Bearer $TOKEN" -H "$VER" -H "x-ms-blob-type: BlockBlob" \
  --data-binary "hello-v2" "$ACCT/scratch/a.txt" -w "\nHTTP %{http_code}\n" 2>&1 | tail -2

echo "=== 3. try DELETE a.txt (expect DENIED 409) ==="
curl -sS -X DELETE -H "Authorization: Bearer $TOKEN" -H "$VER" \
  "$ACCT/scratch/a.txt" -w "\nHTTP %{http_code}\n" 2>&1 | tail -2

echo "=== 4. upload NEW blob b.txt (expect 201) ==="
curl -sS -X PUT -H "Authorization: Bearer $TOKEN" -H "$VER" -H "x-ms-blob-type: BlockBlob" \
  --data-binary "hello-b" "$ACCT/scratch/b.txt" -w "\nHTTP %{http_code}\n" 2>&1 | tail -2
