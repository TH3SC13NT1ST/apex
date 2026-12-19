#!/usr/bin/env bash
# One-time bootstrap for the APEX cloud server (Ubuntu 24.04 LTS on a Google Cloud e2-micro).
#
# Run once from the Google Cloud console's "SSH" window:
#   curl -fsSL https://raw.githubusercontent.com/TH3SC13NT1ST/apex/continuous-monitoring/deploy/bootstrap.sh \
#     | sudo bash -s -- "<admin SSH public key>"
#
# What it does, and nothing more:
#   * sets the clock to Central time (the schedules are 7:00 AM and Sunday 9:00 AM Central);
#   * creates `apexadmin`, an admin login that accepts only the SSH public key given above
#     (no password), used to install and update APEX (deploy/install.sh);
#   * creates `apex`, the unprivileged user the services run as, and a deploy key that lets the
#     server push to the private data repository only (you add the public half on GitHub);
#   * installs Tailscale and joins your tailnet (you approve it in the browser).
# It installs no APEX code and stores no Kalshi credentials. Live trading cannot run on the server:
# there is no key and no data/autotrade/live.json there.
set -euo pipefail

KEY="${1:-}"
case "$KEY" in
  ssh-ed25519\ *|ssh-rsa\ *) ;;
  *) echo "Usage: bootstrap.sh '<ssh public key>'"; exit 1 ;;
esac
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }

echo "== Clock: Central time"
timedatectl set-timezone America/Chicago

echo "== Admin login (SSH key only)"
id apexadmin >/dev/null 2>&1 || useradd -m -s /bin/bash apexadmin
install -d -m 700 -o apexadmin -g apexadmin /home/apexadmin/.ssh
touch /home/apexadmin/.ssh/authorized_keys
grep -qxF "$KEY" /home/apexadmin/.ssh/authorized_keys || echo "$KEY" >> /home/apexadmin/.ssh/authorized_keys
chown apexadmin:apexadmin /home/apexadmin/.ssh/authorized_keys
chmod 600 /home/apexadmin/.ssh/authorized_keys
echo "apexadmin ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-apexadmin
chmod 440 /etc/sudoers.d/90-apexadmin

echo "== Service user and data-repository deploy key"
id apex >/dev/null 2>&1 || useradd -m -s /bin/bash apex
install -d -m 700 -o apex -g apex /home/apex/.ssh
if [ ! -f /home/apex/.ssh/apex_data ]; then
  sudo -u apex ssh-keygen -q -t ed25519 -N "" -C "apex-server data sync" -f /home/apex/.ssh/apex_data
fi
cat > /home/apex/.ssh/config <<'EOF'
Host github.com
  IdentityFile ~/.ssh/apex_data
  IdentitiesOnly yes
EOF
ssh-keyscan -t ed25519 github.com 2>/dev/null > /home/apex/.ssh/known_hosts
chown apex:apex /home/apex/.ssh/config /home/apex/.ssh/known_hosts
chmod 600 /home/apex/.ssh/config

echo "== Tailscale"
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
echo
echo ">>> Open the link Tailscale prints below and approve the device (sign in as you did on your laptop)."
tailscale up --hostname=apex

echo
echo "================================================================"
echo "Done. Two things to send back or do:"
echo
echo "1. Add this deploy key to github.com/TH3SC13NT1ST/apex-data:"
echo "   Settings > Deploy keys > Add deploy key, title 'apex server',"
echo "   paste the line below and tick 'Allow write access':"
echo
cat /home/apex/.ssh/apex_data.pub
echo
echo "2. Server's Tailscale address: $(tailscale ip -4 2>/dev/null | head -1)"
echo "================================================================"
