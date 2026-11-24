@echo off
rem ThermoDensity Studio launcher for Windows.
rem Starts the local console with the virtual environment python and opens the browser.
setlocal enabledelayedexpansion
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYW=%ROOT%\.venv\Scripts\pythonw.exe"
set "PY=%ROOT%\.venv\Scripts\python.exe"

if exist "%PYW%" (
    start "" /D "%ROOT%" "%PYW%" -m thermodensity %*
    exit /b 0
)
if exist "%PY%" (
    "%PY%" -m thermodensity %*
    exit /b !errorlevel!
)

echo.
echo ThermoDensity Studio cannot start.
echo Virtual environment not found: "%ROOT%\.venv"
echo.
echo Install it from the project folder with:
echo     uv sync --locked --python 3.11
echo.
pause
exit /b 1
