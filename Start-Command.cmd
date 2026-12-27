@echo off
setlocal
cd /d "%~dp0"
title JARVIS - Command View
python -B server.py --command-window
if errorlevel 1 pause
