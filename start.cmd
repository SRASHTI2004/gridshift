@echo off
setlocal
cd /d "%~dp0"
if not defined PORT set "PORT=8050"
set "GRIDSHIFT_PY=.venv-local\Scripts\python.exe"
if not exist "%GRIDSHIFT_PY%" (
  if exist ".venv-local" (
    echo Existing .venv-local has no Python executable. Preserve or rename it before setup.
    exit /b 1
  )
  where py >nul 2>nul
  if errorlevel 1 (
    python -m venv .venv-local
  ) else (
    py -3.12 -m venv .venv-local
  )
  if errorlevel 1 exit /b 1
)
"%GRIDSHIFT_PY%" -c "import sys; assert sys.version_info[:2] == (3, 12)"
if errorlevel 1 (
  echo .venv-local needs a working Python 3.12 environment. See README.md.
  exit /b 1
)
"%GRIDSHIFT_PY%" -c "import fastapi, uvicorn, scipy, pydantic; from scipy.optimize import milp" 2>nul
if errorlevel 1 (
  "%GRIDSHIFT_PY%" -m pip install -r requirements.txt
  if errorlevel 1 exit /b 1
)
"%GRIDSHIFT_PY%" -m uvicorn gridshift.api:app --app-dir backend --host 127.0.0.1 --port %PORT%
exit /b %errorlevel%
