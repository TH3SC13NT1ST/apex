@echo off
rem Weekly job. Run by Windows Task Scheduler ("APEX weekly research cycle") on Sundays at 9:00 AM Central.
rem Runs the Evolution Engine's research cycle (src\evolution\cycle.py): diagnostics, mistake analysis,
rem paper search, pre-registered experiments, weekly report, dashboard export. It reads data\apex.db
rem read-only, writes only under data\evolution\ and web\public\data\evolution.json, never trades,
rem and skips itself if the daily pipeline is running. Re-register with scripts\register_evolution_task.ps1.
cd /d "%~dp0.."
if not exist logs mkdir logs
echo. >> logs\evolution.log
echo === scheduled research cycle %DATE% %TIME% === >> logs\evolution.log
".venv\Scripts\python.exe" src\evolve.py run >> logs\evolution.log 2>&1
rem New dev-period prices for the extra problems (resumable; skips files on disk), then automated fixes:
rem a failed, fixable self-check becomes a reviewed branch (src\evolution\fixer.py). Nothing is merged.
".venv\Scripts\python.exe" src\evolve.py fetch-history --max 300 >> logs\evolution.log 2>&1
".venv\Scripts\python.exe" src\evolve.py fix >> logs\evolution.log 2>&1
if exist data\.git (
  git -C data add -A evolution >> logs\evolution.log 2>&1
  git -C data commit -q -m "weekly research cycle" >> logs\evolution.log 2>&1
  git -C data push -q >> logs\evolution.log 2>&1
)
