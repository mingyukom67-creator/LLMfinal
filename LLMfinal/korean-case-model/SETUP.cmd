@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install torch==2.11.0 --index-url https://download.pytorch.org/whl/cu128
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Setup complete. Open START.cmd.
pause
exit /b 0
:failed
echo Setup failed. Read the error above.
pause
exit /b 1
