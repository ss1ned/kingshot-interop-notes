@echo off
cd /d "%~dp0"
echo Local sproto test service only. iPhone login is not implemented.
python -m offline.server
if errorlevel 1 pause
