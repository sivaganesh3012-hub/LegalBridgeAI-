@echo off
cd /d "%~dp0"
set LEGALBERT_MODEL=AnuragBodkhe/contractguard-clause-classifier
set LEGALBERT_SUBFOLDER=weights
set PORT=8001
if not defined HF_HOME set "HF_HOME=%USERPROFILE%\.cache\huggingface"
echo LegalBERT will run on this computer. First startup downloads several hundred MB.
echo Read the model card and license before using outputs beyond academic evaluation.
if exist "..\venv\Scripts\python.exe" (
    "..\venv\Scripts\python.exe" launch.py --advanced --use-current
) else (
    py -3.14 launch.py --advanced
)
if errorlevel 1 pause

