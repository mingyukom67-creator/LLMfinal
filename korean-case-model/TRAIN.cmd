@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "CASE_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%CASE_PYTHON%" set "CASE_PYTHON=%~dp0..\the-clue-finetune\.venv\Scripts\python.exe"
"%CASE_PYTHON%" -m case_model.train --steps 60
pause
