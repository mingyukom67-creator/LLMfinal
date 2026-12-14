@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "CASE_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%CASE_PYTHON%" set "CASE_PYTHON=%~dp0..\the-clue-finetune\.venv\Scripts\python.exe"
if not exist "%CASE_PYTHON%" (
  echo Python environment missing. Run SETUP.cmd first.
  pause
  exit /b 1
)
"%CASE_PYTHON%" -m case_model.gui
if errorlevel 1 pause
