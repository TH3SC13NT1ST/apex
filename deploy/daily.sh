#!/usr/bin/env bash
# Daily job (timer apex-daily, 7:00 AM Central). Same work as the laptop's scripts/record_live.cmd:
# record, ETF prices, ingest, settle, paper trades, research, health checks, dashboard export.
set -uo pipefail
APP=/opt/apex
cd "$APP"
deploy/sync.sh pull || true
.venv/bin/python src/pipeline.py --record --etf
rc=$?
echo "{\"date\": \"$(date +%F)\", \"finished\": \"$(date -Iseconds)\", \"exit\": $rc}" > logs/daily_last.json
deploy/sync.sh push "server daily $(date +%F)"
# 3 = another pipeline run held the lock; not a failure.
[ "$rc" = 0 ] || [ "$rc" = 3 ]
