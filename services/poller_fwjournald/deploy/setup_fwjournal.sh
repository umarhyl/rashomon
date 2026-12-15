#!/usr/bin/env bash
# fw-01 journal exporter — restricted SSH account for M3's mgmt-side poller.
# Contract (docs/m3-integration.md): fixed command, no shell, no PTY,
# no forwarding, JSON journal lines for the deny prefix, nonzero on failure.
# LESSON (deployed 2026-12-15): nologin as shell breaks ForceCommand
# (sshd execs the login shell, which refuses). Fix = purpose-built shell
# script at /usr/local/sbin/fwjournal-shell that execs journalctl directly.
set -euo pipefail

sudo tee /usr/local/sbin/fwjournal-shell > /dev/null <<'EOF'
#!/bin/sh
exec journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '
EOF
sudo chmod 755 /usr/local/sbin/fwjournal-shell

sudo useradd -m -s /usr/local/sbin/fwjournal-shell fwjournal 2>/dev/null || \
  sudo usermod -s /usr/local/sbin/fwjournal-shell fwjournal
sudo usermod -a -G systemd-journal fwjournal

sudo mkdir -p /home/fwjournal/.ssh
sudo chmod 700 /home/fwjournal/.ssh
# authorized_keys entry is appended by deploy with the mgmt-01 public half:
#   restrict,command="journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '" ssh-ed25519 <MGMT PUB>
sudo tee /etc/ssh/sshd_config.d/rrb-fwjournal.conf > /dev/null <<'EOF'
Match User fwjournal
    PasswordAuthentication no
    AllowTcpForwarding no
    AllowAgentForwarding no
    PermitTTY no
    X11Forwarding no
    ForceCommand journalctl -k --no-pager -o json --grep='^fw PROD->BKUP DENY '
EOF
sudo sshd -t && sudo systemctl reload ssh
echo "fwjournal exporter ready"
