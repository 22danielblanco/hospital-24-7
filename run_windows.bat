@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher not found. Install Python 3.11 or later and try again.
  pause
  exit /b 1
)
py -3.11 --version >nul 2>nul
if errorlevel 1 (
  set "PY_CMD=py -3"
) else (
  set "PY_CMD=py -3.11"
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto :error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 goto :error
if not exist ".env" copy .env.example .env >nul
echo.
echo Starting Hospital 24/7 at http://127.0.0.1:8000
python run.py
pause
exit /b 0
:error
echo.
echo Setup failed. Check Python version and Internet access for the initial install.
pause
exit /b 1
