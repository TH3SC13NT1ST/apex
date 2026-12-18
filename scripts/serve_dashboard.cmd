@echo off
rem Open the APEX dashboard at http://localhost:8765 (or APEX_PORT).
rem If APEX is already running it just opens the browser; otherwise it builds the app and starts
rem the local server (src\serve.py), which reads fresh data on every request and stays on 127.0.0.1.
setlocal
cd /d "%~dp0.."
if "%APEX_PORT%"=="" set APEX_PORT=8765

powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri http://127.0.0.1:%APEX_PORT%/api/status -TimeoutSec 2; if ($r.app -eq 'apex') { exit 0 } else { exit 2 } } catch { if ($_.Exception.Response) { exit 2 } else { exit 1 } }"
if %errorlevel%==0 (
  echo APEX is already running. Opening it.
  start "" http://localhost:%APEX_PORT%/
  exit /b 0
)
if %errorlevel%==2 (
  echo Port %APEX_PORT% is in use by another program. Run: set APEX_PORT=8766 and start this script again.
  pause
  exit /b 1
)

pushd web
if not exist node_modules (
  call npm ci || goto :fail
)
call npm run build || goto :fail
popd

start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process http://localhost:%APEX_PORT%/"
".venv\Scripts\python.exe" src\serve.py --port %APEX_PORT%
exit /b %errorlevel%

:fail
popd
echo Build failed. See the messages above.
pause
exit /b 1
