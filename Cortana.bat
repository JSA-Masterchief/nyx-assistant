@echo off
rem Double-click to start Cortana. Extra arguments pass through, e.g. Cortana.bat --text
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Cortana for the first time...
  python -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" -m cortana %*
exit /b %errorlevel%
:fail
echo Setup failed. See README.md, "Install".
pause
