@echo off
rem ThermoDensity Studio launcher for Windows.
rem Starts the local console in the background and opens the browser.
rem Stop it with stop-windows.cmd in the project folder or "thermodensity --stop".
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" goto missing

".venv\Scripts\python.exe" -m thermodensity --start %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo.
echo ThermoDensity Studio cannot start.
echo Virtual environment not found: "%~dp0..\.venv"
echo.
echo Install it from the project folder with:
echo     uv sync --locked --python 3.11
echo.
pause
exit /b 1

:failed
echo.
echo ThermoDensity Studio could not start. See the message above.
pause
exit /b 1
