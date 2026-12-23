@echo off
rem Double-click to start Nyx. Extra arguments pass through, e.g. Nyx.bat --text
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Nyx for the first time...
  python -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" -m nyx %*
exit /b %errorlevel%
:fail
echo Setup failed. See README.md, "Install".
pause
