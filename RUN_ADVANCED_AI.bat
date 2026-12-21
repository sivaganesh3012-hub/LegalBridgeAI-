@echo off
cd /d "%~dp0"
python launch.py --advanced
if errorlevel 1 pause

