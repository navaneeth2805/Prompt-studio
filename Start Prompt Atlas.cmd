@echo off
setlocal
cd /d "%~dp0"
python -c "import sqlite3" >nul 2>nul
if errorlevel 1 goto use_launcher
python server.py %*
goto finish
:use_launcher
py -3 server.py %*
:finish
if errorlevel 1 pause

