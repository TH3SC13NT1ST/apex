#!/usr/bin/env bash
# Install or update APEX on the cloud server. Run as apexadmin:  sudo bash /opt/apex/deploy/install.sh
# (the first time: curl the file from GitHub, or copy it over). Safe to run again: it updates the code
# to the latest commit of $APEX_BRANCH, reinstalls dependencies, rebuilds the dashboard and restarts
# the services. It never touches the Kalshi key (there is none on the server) and never enables live
# trading. See docs/cloud.md.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }

BRANCH="${APEX_BRANCH:-continuous-monitoring}"
APP=/opt/apex
DATA_REPO=git@github.com:TH3SC13NT1ST/apex-data.git
as_apex() { sudo -u apex -H "$@"; }

echo "== System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git python3-venv python3-pip curl ca-certificates unattended-upgrades
if ! node --version 2>/dev/null | grep -qE '^v(2[2-9]|[3-9][0-9])'; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt-get install -y -q nodejs
fi

echo "== Swap (the e2-micro has 1 GB of memory)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== Security updates install themselves; reboot at 4:30 AM if one needs it"
cat > /etc/apt/apt.conf.d/52apex-reboot <<'CONF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
CONF
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nSystemMaxUse=200M\n' > /etc/systemd/journald.conf.d/apex.conf

echo "== Code ($BRANCH)"
install -d -o apex -g apex "$APP"
if [ ! -d "$APP/.git" ]; then
  as_apex git clone -q -b "$BRANCH" https://github.com/TH3SC13NT1ST/apex.git "$APP"
fi
as_apex git -C "$APP" fetch -q origin "$BRANCH"
as_apex git -C "$APP" checkout -q "$BRANCH"
as_apex git -C "$APP" merge -q --ff-only "origin/$BRANCH"

echo "== Data (private repository)"
if [ ! -d "$APP/data/.git" ]; then
  as_apex git clone -q "$DATA_REPO" "$APP/data"
fi
as_apex git -C "$APP/data" config user.name apex-server
as_apex git -C "$APP/data" config user.email apex-server@users.noreply.github.com
as_apex git -C "$APP/data" config pull.rebase true
install -d -o apex -g apex "$APP/logs"

echo "== Python environment"
[ -x "$APP/.venv/bin/python" ] || as_apex python3 -m venv "$APP/.venv"
as_apex "$APP/.venv/bin/pip" install -q --upgrade pip
as_apex "$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

echo "== Dashboard build"
as_apex bash -c "cd $APP/web && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent"

echo "== Settings (/etc/apex/env)"
install -d -m 750 -o root -g apex /etc/apex
ENV=/etc/apex/env
[ -f "$ENV" ] || touch "$ENV"
chown root:apex "$ENV"; chmod 640 "$ENV"
setvar() { grep -q "^$1=" "$ENV" && sed -i "s|^$1=.*|$1=$2|" "$ENV" || echo "$1=$2" >> "$ENV"; }
setvar APEX_SOURCE server
grep -q '^APEX_NTFY_TOPIC=' "$ENV" || setvar APEX_NTFY_TOPIC "apex-$(head -c 18 /dev/urandom | base64 | tr -dc 'a-z0-9' | head -c 20)"
TSNAME=$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' || true)
[ -n "$TSNAME" ] && setvar APEX_ALLOWED_HOSTS "$TSNAME"

echo "== Services"
cp "$APP"/deploy/systemd/apex-*.service "$APP"/deploy/systemd/apex-*.timer /etc/systemd/system/
chmod +x "$APP"/deploy/*.sh
install -d -o apex -g apex /var/backups/apex
systemctl daemon-reload
systemctl enable -q --now apex-recorder.service apex-dashboard.service
systemctl enable -q --now apex-daily.timer apex-release.timer apex-weekly.timer apex-sync.timer \
  apex-backup.timer apex-health.timer
systemctl restart apex-recorder.service apex-dashboard.service

echo "== Private dashboard over Tailscale"
tailscale serve --bg 8765 >/dev/null 2>&1 || echo "  (tailscale serve failed: turn on HTTPS certificates in the Tailscale admin console, DNS page)"

echo
echo "Installed $(git -C "$APP" log -1 --format='%h %s')."
[ -n "$TSNAME" ] && echo "Dashboard: https://$TSNAME"
systemctl --no-pager --plain list-timers 'apex-*' | head -12
