@echo off
rem Daily paper-trading recorder. Run by Windows Task Scheduler ("APEX record live Kalshi prices").
cd /d "%~dp0.."
if not exist logs mkdir logs
".venv\Scripts\python.exe" src\record_live.py >> logs\record_live.log 2>&1
