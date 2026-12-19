# APEX on a cloud server (24/7)

APEX runs on a Google Cloud e2-micro (always-free tier: us-central1, Standard persistent disk,
30 GB) so it keeps collecting and learning when the laptop and desktop are off. Plan, costs and
alternatives: the "APEX 24/7 in the cloud" doc. Decision log: docs/decisions.md.

## What runs where

| Job | Server (systemd) | When |
| --- | --- | --- |
| Continuous recorder + automatic paper trading | `apex-recorder.service` | always; restarts 30 s after any crash |
| Dashboard (127.0.0.1:8765, via Tailscale Serve) | `apex-dashboard.service` | always |
| Daily pipeline | `apex-daily.timer` → `deploy/daily.sh` | 7:00 AM Central (catches up after downtime) |
| Release-window recording | `apex-release.timer` | every 5 min |
| Weekly research cycle + history fetch | `apex-weekly.timer` → `deploy/weekly.sh` | Sundays 9:00 AM Central |
| Sync with the private data repo + heartbeat | `apex-sync.timer` → `deploy/sync.sh` | hourly, and after each job |
| Nightly snapshot (14 kept, `/var/backups/apex`) | `apex-backup.timer` | 2:30 AM Central |
| Health check, ntfy alerts on change | `apex-health.timer` → `src/health.py` | every 10 min |

Stays on the laptop: the Kalshi key and `data/autotrade/live.json` (never on the server, never in
the data repo), and the weekly automated fix sessions (they need Claude Code).

Outside the server: `.github/workflows/watchdog.yml` in the private `apex-data` repo (source:
`deploy/data-repo/watchdog.yml`) checks hourly that the server pushed within 3 hours, emails you
through a failed run if not, and runs the daily pipeline on GitHub if no daily run happened by 9 AM.

## Setup (once)

1. Create the private repo `TH3SC13NT1ST/apex-data` and push the laptop's data to it with
   `deploy/data-repo/gitignore` as its `.gitignore`.
2. Create the VM (e2-micro, us-central1, Ubuntu 24.04 LTS, Standard persistent disk 30 GB).
3. In its SSH window: `curl -fsSL https://raw.githubusercontent.com/TH3SC13NT1ST/apex/<branch>/deploy/bootstrap.sh | sudo bash -s -- "<admin SSH public key>"`.
   Approve the Tailscale link, then add the printed deploy key to apex-data with write access.
4. In the Tailscale admin console, Machines, `apex`: **Disable key expiry** (otherwise the server
   drops off the tailnet after 180 days).
5. From the laptop: `ssh apexadmin@<tailscale ip>` then `sudo bash /opt/apex/deploy/install.sh`
   (first time: fetch install.sh from GitHub). Stop the laptop's collection tasks first so both
   machines don't paper-trade the same markets.

## Everyday commands (on the server)

```
systemctl list-timers 'apex-*'           # schedule
systemctl status apex-recorder           # recorder state
journalctl -u apex-daily -n 100          # last daily run's output
cat /opt/apex/logs/health.json           # latest health check
sudo bash /opt/apex/deploy/install.sh    # update to the latest code and restart
```

Updating code is manual on purpose: nothing deploys itself. `APEX_BRANCH` picks the branch
(default `continuous-monitoring` until it is merged).

## Recovery

- **Server lost or broken:** create a new VM and repeat setup steps 2–5. Everything comes back from
  apex-data; at most the current hour's recorder quotes are lost (or restore a nightly snapshot).
- **Server down for a while:** the watchdog emails you and runs the daily job on GitHub. Restart the
  VM from the Google Cloud console; services and timers start themselves and missed timers catch up.
- **Stop everything:** `sudo systemctl disable --now apex-recorder apex-dashboard 'apex-*.timer'`,
  or stop the VM in the console (a stopped e2-micro costs nothing; its disk stays within the free 30 GB).
