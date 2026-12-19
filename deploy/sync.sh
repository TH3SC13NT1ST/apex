#!/usr/bin/env bash
# Sync /opt/apex/data with the private data repository.
#   sync.sh pull              fetch what other machines pushed
#   sync.sh push [message]    commit new data plus a heartbeat, then push (hourly, and after each job)
# Today's uncompressed recorder files are not committed (they change every minute); the recorder
# compresses each finished day, and that .gz file is committed. data/.gitignore lists the rest.
set -uo pipefail
APP=/opt/apex
cd "$APP/data" || exit 1
exec 9>/tmp/apex-sync.lock
flock -w 900 9 || { echo "another sync is running"; exit 0; }

pull() { git pull -q --rebase --autostash || { git rebase --abort 2>/dev/null; return 1; }; }

case "${1:-push}" in
  pull) pull ;;
  push)
    msg="${2:-server hourly sync}"
    if [ -e .pipeline.lock ] && [ "$msg" = "server hourly sync" ]; then
      echo "pipeline running; skipping this hourly sync"; exit 0
    fi
    "$APP/.venv/bin/python" "$APP/src/health.py" --heartbeat state/server_heartbeat.json || true
    git add -A
    git diff --cached --quiet || git commit -q -m "$msg"
    for i in 1 2 3 4; do
      pull && git push -q && exit 0
      sleep $((i * 20))
    done
    echo "push failed after 4 tries"; exit 1 ;;
  *) echo "usage: sync.sh pull | push [message]"; exit 2 ;;
esac
