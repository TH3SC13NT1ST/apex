#!/usr/bin/env bash
# Weekly research cycle (timer apex-weekly, Sundays 9:00 AM Central): the Evolution Engine's cycle,
# then new dev-period history for the extra problems. Automated fix sessions need Claude Code and stay
# on the laptop (scripts/evolution_weekly.cmd); nothing here merges or promotes anything.
set -uo pipefail
APP=/opt/apex
cd "$APP"
deploy/sync.sh pull || true
.venv/bin/python src/evolve.py run
rc=$?
.venv/bin/python src/evolve.py fetch-history --max 300 || true
deploy/sync.sh push "server weekly research cycle $(date +%F)"
.venv/bin/python src/health.py --notify "Weekly research cycle finished" \
  "$( [ $rc = 0 ] && echo 'The report is on the Evolution Engine page.' || echo "It failed (exit $rc). Details: journalctl -u apex-weekly" )" || true
exit $rc
