@echo off
setlocal
cd /d "%~dp0"
title Prepare official Stockfish 19
if not exist ".venv\Scripts\python.exe" (
  echo Run START.bat once first so Python dependencies are ready.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" ensure_stockfish.py
pause
