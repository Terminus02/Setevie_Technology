@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv || goto :failed
    ) else (
        py -3.13 -m venv .venv || goto :failed
    )
)
".venv\Scripts\python.exe" -X utf8 -m pip --disable-pip-version-check install -r requirements-test.txt || goto :failed
".venv\Scripts\python.exe" -X utf8 run_tests.py --show-report %*
set "RESULT=%ERRORLEVEL%"
echo Exit code: %RESULT%
exit /b %RESULT%

:failed
echo Could not prepare the Python environment.
exit /b 1
