@echo off
setlocal
title IT Support Portal
cd /d "%~dp0"

if not exist "app.py" (
    echo Put this launcher beside app.py in your IT Support Portal folder.
    goto :failed
)
if not exist "requirements.txt" goto :failed

set "PORTAL_PYTHON=.venv\Scripts\python.exe"
if not exist "%PORTAL_PYTHON%" (
    echo Creating the local Python environment...
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :failed
)

fc /b "requirements.txt" ".venv\portal-requirements.txt" >nul 2>&1
if errorlevel 1 (
    echo Installing portal dependencies...
    "%PORTAL_PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 goto :failed
    copy /y "requirements.txt" ".venv\portal-requirements.txt" >nul
    if errorlevel 1 goto :failed
)

if not exist "instance\support_portal.db" (
    echo Creating the demo database...
    "%PORTAL_PYTHON%" init_db.py
    if errorlevel 1 goto :failed
) else (
    echo Checking the help desk database schema...
    "%PORTAL_PYTHON%" -m flask --app app upgrade-desk
    if errorlevel 1 goto :failed
)

echo Starting the portal at http://127.0.0.1:5000/
echo Keep this window open. Press Ctrl+C to stop the portal.
start "" /b powershell.exe -NoProfile -NonInteractive -Command "$url='http://127.0.0.1:5000/'; for ($i=0; $i -lt 20; $i++) { try { Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1 -ErrorAction Stop | Out-Null; Start-Process $url; exit } catch { Start-Sleep -Milliseconds 500 } }"
"%PORTAL_PYTHON%" -m flask --app app run --host 127.0.0.1 --port 5000
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo The portal could not start. Check the message above.
pause
exit /b 1
