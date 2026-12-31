@echo off
setlocal
title FieldLedger PRESENTATION demo - keep this window open
cd /d "%~dp0"
netstat -ano | findstr /r /c:":8788 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo The presentation demo is already running. Open http://127.0.0.1:8788
  echo To start again with fresh data, close the other black window first.
  echo.
  start "" http://127.0.0.1:8788
  pause
  exit /b 0
)
echo.
echo  Making fresh practice data with today's dates. This takes about 20 seconds.
echo  Your real data and the other demo are not touched.
echo.
".venv\Scripts\python.exe" -B tools\make_demo.py show
if errorlevel 1 (
  echo.
  echo  The practice data could not be made. See the message above.
  pause
  exit /b 1
)
set "FIELDLEDGER_DATA=%~dp0outputs\Presentation demo data"
set "FIELDLEDGER_DEMO=1"
set "SCANIFY_TOKEN="
echo.
echo  The browser will open at http://127.0.0.1:8788
echo  Logins: outputs\Presentation demo files\Demo logins.txt (opens by itself)
echo  Keep this window open while you present. Close it to stop.
echo  Starting this file again gives fresh data, as if nothing was done.
echo.
start "" notepad "%~dp0outputs\Presentation demo files\Demo logins.txt"
start "" cmd /c "timeout /t 5 /nobreak >nul & start http://127.0.0.1:8788"
".venv\Scripts\python.exe" run_fieldledger.py 8788
