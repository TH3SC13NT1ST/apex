@echo off
rem Run at sign-in by the task "APEX catch up missed run": runs the daily job only if
rem today's 7:00 AM run was missed (src\catch_up.py decides). Read-only public data only.
cd /d "%~dp0.."
".venv\Scripts\python.exe" src\catch_up.py
if errorlevel 1 call scripts\record_live.cmd
