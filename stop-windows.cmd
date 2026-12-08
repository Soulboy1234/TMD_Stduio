@echo off
rem Stop ThermoDensity Studio (Windows). Double-click to run.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%PYTHONPATH%"

if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -c "import sys, thermodensity; raise SystemExit(sys.version_info[:2] != (3, 11))" >nul 2>&1
if errorlevel 1 goto missing

".venv\Scripts\python.exe" -m thermodensity --stop %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo The current directory has no usable Python 3.11 environment. Run:
echo   uv sync --locked --python 3.11
echo.
pause
exit /b 1

:failed
echo.
echo Stop failed. See the message above or the log under the data root.
pause
exit /b 1
