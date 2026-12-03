@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker compose -p setevie-pr12 down
exit /b %ERRORLEVEL%
