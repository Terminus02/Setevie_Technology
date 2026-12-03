@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker compose -p setevie-pr12 up -d --build --wait
if errorlevel 1 goto :failed
docker compose -p setevie-pr12 ps
exit /b %ERRORLEVEL%

:failed
echo Docker failed. Check Docker Engine and the output above.
exit /b 1
