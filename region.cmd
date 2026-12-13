@echo off
cd /d "%~dp0"
python -m offline.region_console
if errorlevel 1 pause
