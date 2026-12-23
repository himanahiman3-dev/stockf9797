@echo off
setlocal
cd /d "%~dp0"
title Chess Sight - Diagnostics
if not exist ".venv\Scripts\python.exe" (
  echo Run START.bat once to create the Python environment first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m py_compile main_arrow.py board_recognize.py chess_state.py config_utils.py frame_stability.py image_filters.py install_stockfish19.py ensure_stockfish.py calibrate.py time_control.py debug_utils.py engine_worker.py tests\test_time_control.py tests\test_transition_recovery.py screen_stability.py unsafe_overlay.py
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto failed
echo.
echo All available checks passed.
pause
exit /b 0
:failed
echo.
echo One or more checks failed. Copy the full text above.
pause
exit /b 1
