@echo off
rem Build and open the dashboard locally at http://localhost:4173 (data from the last pipeline run).
cd /d "%~dp0..\web"
call npm run build && call npx vite preview --port 4173 --open
