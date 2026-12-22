@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo VoiceForge needs Python 3.11 or newer: https://www.python.org/downloads/
  pause
  exit /b 1
)
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys, numpy; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 goto start

echo VoiceForge needs Python 3.11+ with NumPy.
echo It can be downloaded once from pypi.org into the folder ".venv" next to this file.
choice /c YN /m "Download it now"
if errorlevel 2 exit /b 1
python -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
set "PY=.venv\Scripts\python.exe"

:start
"%PY%" -m voiceforge.server --open %*
if errorlevel 1 pause
exit /b

:failed
echo The installation did not finish. See the messages above.
pause
exit /b 1
