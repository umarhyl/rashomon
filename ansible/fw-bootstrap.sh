#!/usr/bin/env bash
# Bootstrap nftables crown-jewel ruleset on fw-01.
# P-1: only the backup server may initiate toward production (port 22);
#      production-initiated flows toward the backup zone are dropped + logged.
# NOTE: port 873 does not exist in this stack (rsync is not used).
# Zones as named sets (saddr/daddr) — single fw NIC is a deliberate Azure constraint.
set -euo pipefail

sudo mkdir -p /etc/lab/fw

sudo tee /etc/lab/fw/nftables.conf > /dev/null <<'EOF'
#!/usr/sbin/nft -f
flush ruleset

table inet fw {
  set zone_prod {
    type ipv4_addr; flags interval;
    elements = { 10.11.10.0/24, 10.11.20.0/24 }
  }
  set zone_bkup {
    type ipv4_addr; flags interval;
    elements = { 10.12.30.0/24 }
  }
  set zone_mgmt {
    type ipv4_addr; flags interval;
    elements = { 10.11.90.0/24, 10.12.90.0/24 }
  }

  chain forward {
    type filter hook forward priority 0; policy drop;

    # replies to mgmt/backup-initiated flows
    ct state established,related accept

    # mgmt admin: full reach (Ansible, pulls, drills)
    ip saddr @zone_mgmt accept comment "mgmt admin"

    # crown jewel: backup pull (sshfs bridge rides SSH 22 ONLY)
    ip saddr 10.12.30.5 ip daddr @zone_prod tcp dport 22 ct state new accept comment "backup pull"

    # intra-prod: app (DMZ analog) -> db (data zone), DB port only
    ip saddr 10.11.10.5 ip daddr 10.11.20.5 tcp dport 5432 ct state new accept comment "app to db"

    # explicit, logged, counted deny: prod -> backup
    ip saddr @zone_prod ip daddr @zone_bkup counter log prefix "fw PROD->BKUP DENY " drop

    # everything else: default drop (policy)
  }

  chain input {
    type filter hook input priority 0; policy drop;
    ct state established,related accept
    ip saddr @zone_mgmt tcp dport 22 accept comment "mgmt ssh"
  }
}
EOF

sudo apt-get update -qq
sudo apt-get install -y -qq nftables tcpdump netcat-openbsd
sudo systemctl enable nftables
sudo nft -f /etc/lab/fw/nftables.conf
echo "net.ipv4.ip_forward = 1" | sudo tee /etc/sysctl.d/99-fwd.conf
sudo sysctl -p /etc/sysctl.d/99-fwd.conf
echo "--- ruleset loaded ---"
sudo nft list ruleset | head -20
