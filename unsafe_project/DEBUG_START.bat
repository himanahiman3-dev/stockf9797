@echo off
setlocal
cd /d "%~dp0"
title Chess Sight - Debug Launch

echo ==================================
echo       CHESS SIGHT DEBUG
echo ==================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Python environment not found!
    pause
    exit /b 1
)

echo Starting Chess Sight...
echo.

".venv\Scripts\python.exe" -u -X faulthandler main_arrow.py > startup.log 2>&1

set "RC=%ERRORLEVEL%"

echo.
echo ==================================
echo Python exit code: %RC%
echo ==================================
echo.

if exist startup.log (
    echo APPLICATION LOG:
    type startup.log
)

echo.
echo Log saved to startup.log
pause