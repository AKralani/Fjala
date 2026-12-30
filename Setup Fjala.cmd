@echo off
setlocal
cd /d "%~dp0"
py -3.13 -c "import sys" >nul 2>&1
if errorlevel 1 (
  python -X utf8 install.py %*
) else (
  py -3.13 -X utf8 install.py %*
)
if errorlevel 1 (
  echo Setup failed. Check Python 3.13, Node.js 24 and your internet connection.
  pause
  exit /b 1
)
echo Ready. Open Start Fjala.cmd.
