@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (py -3.11 -m venv .venv || python -m venv .venv)
.venv\Scripts\python.exe -m pip install -r requirements-ai.txt || goto fail
echo Supply CSV with contract_id,text,label columns. Use independently labeled contracts for academic evaluation.
set /p DATASET=Path to labeled CSV: 
if not exist "%DATASET%" goto fail
.venv\Scripts\python.exe ml\train_legalbert.py "%DATASET%" || goto fail
echo Training complete. Start RUN_ADVANCED_AI.bat to use checkpoint.
pause
exit /b
:fail
echo Training failed or dataset unavailable. See README.md.
pause

