@echo off
rem Stop ThermoDensity Studio (Windows). Double-click to run.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" goto missing

".venv\Scripts\python.exe" -m thermodensity --stop %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo Missing .venv. Run this once in the repository root:
echo   uv sync --locked --python 3.11
echo.
pause
exit /b 1

:failed
echo.
echo Stop failed. See the message above or the log under the data root.
pause
exit /b 1
