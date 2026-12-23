@echo off
setlocal
cd /d "%~dp0"
title Chess Sight - Start

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating Python environment...
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)

".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto python_version

echo [2/4] Checking Python dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo [3/4] Checking project source files...
".venv\Scripts\python.exe" -m py_compile main_arrow.py board_recognize.py chess_state.py config_utils.py frame_stability.py image_filters.py install_stockfish19.py ensure_stockfish.py calibrate.py time_control.py debug_utils.py engine_worker.py tests\test_time_control.py tests\test_transition_recovery.py screen_stability.py unsafe_overlay.py
if errorlevel 1 goto failed

echo [4/4] Preparing the chess engine automatically...
".venv\Scripts\python.exe" ensure_stockfish.py
if errorlevel 1 goto engine_failed

echo.
echo Starting Chess Sight...
".venv\Scripts\python.exe" main_arrow.py
if errorlevel 1 (
  echo.
  echo Chess Sight exited with an error. Read the message above.
  pause
  exit /b 1
)
exit /b 0

:python_version
echo.
echo Python 3.10 or newer is required. Install a supported 64-bit Python version.
pause
exit /b 1

:engine_failed
echo.
echo No working Stockfish engine could be prepared. Check the message above.
pause
exit /b 1

:failed
echo.
echo Setup failed. Check Python 3.10+, internet access, and the error above.
pause
exit /b 1
