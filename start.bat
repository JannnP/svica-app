@echo off
REM Double-click to start SVICA. First run sets everything up (needs Python 3.11+).
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
if not exist ".venv\Scripts\python.exe" (
  echo Setting up for the first time, this takes a minute...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Python was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
REM Installs anything new in requirements.txt (quick when nothing changed; skipped without internet)
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt >nul 2>nul
if not exist "data\models\de_en\model\model.bin" echo Tip: for English translations of German/French ads, press "Download translation models" on the Jobs Filters page.
echo SVICA is running at http://127.0.0.1:5077  (close this window to stop it)
".venv\Scripts\python.exe" app.py
pause
