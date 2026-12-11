@echo off
cd /d "%~dp0"
python -m unittest discover -s tests -v
if errorlevel 1 (echo Tests failed) else (echo Local TCP and save tests passed)
pause
