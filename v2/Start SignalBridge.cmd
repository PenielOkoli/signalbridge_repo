@echo off
setlocal
title SignalBridge AI V2 - Press Enter to stop all five services
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Missing v2 virtual environment. See V2_SETUP.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B -u launcher.py
if errorlevel 1 (
  echo SignalBridge could not keep all services running. Review the message above.
  pause
  exit /b 1
)
