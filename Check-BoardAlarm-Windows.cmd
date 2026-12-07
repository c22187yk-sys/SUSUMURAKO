@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.deps;%PYTHONPATH%"
python -c "import bleak" >nul 2>&1
if errorlevel 1 (
  python -m pip install --target .deps -r requirements-ble.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
set "WATCHRTM_CONFIG=config.board-alarm.json"
if not "%~1"=="" set "WATCHRTM_CONFIG=%~1"
python -m watchrtm.alarm_ble
python -m watchrtm.alarm_ble --check --config "%WATCHRTM_CONFIG%"
pause
