@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Run setup.ps1 from the project folder first.
    popd
    pause
    exit /b 1
)
echo Keep this window open. Press Ctrl+C to stop monitoring.
echo For automatic starts at sign-in use tools\install-monitor.ps1 instead.
".venv\Scripts\python.exe" -m jobfinder.monitor run
set "worker_status=%ERRORLEVEL%"
popd
if not "%worker_status%"=="0" pause
exit /b %worker_status%
