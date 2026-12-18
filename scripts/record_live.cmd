@echo off
rem Daily job. Run by Windows Task Scheduler ("APEX record live Kalshi prices") at 7:00 AM Central.
rem Records live Kalshi prices + nowcast, downloads ETF closes, then ingests, settles, paper-trades,
rem re-runs research and rebuilds the dashboard data (src\pipeline.py). Read-only public data only.
rem If data\ is a clone of the private data repo (docs\deployment.md), it syncs with the cloud copy.
cd /d "%~dp0.."
if not exist logs mkdir logs
if exist data\.git git -C data pull -q --rebase >> logs\record_live.log 2>&1
".venv\Scripts\python.exe" src\pipeline.py --record --etf >> logs\record_live.log 2>&1
if exist data\.git (
  git -C data add -A live raw state >> logs\record_live.log 2>&1
  git -C data commit -q -m "laptop run" >> logs\record_live.log 2>&1
  git -C data push -q >> logs\record_live.log 2>&1
)
