@echo off
rem Start ThermoDensity Studio (Windows). Double-click to run.
rem Stop it with stop-windows.cmd.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%PYTHONPATH%"

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys, duckdb, numpy, thermodensity; raise SystemExit(sys.version_info[:2] != (3, 11))" >nul 2>&1
  if not errorlevel 1 goto ready
)

where uv >nul 2>&1
if errorlevel 1 goto missing
echo Rebuilding the local environment for this project location...
uv sync --locked --python 3.11
if errorlevel 1 goto failed

:ready
".venv\Scripts\python.exe" -m thermodensity --start %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo The local environment is missing or invalid, and uv is not on PATH.
echo Install uv, then run this in the current directory:
echo   uv sync --locked --python 3.11
echo.
pause
exit /b 1

:failed
echo.
echo Start failed. See the message above or the log under the data root.
pause
exit /b 1
