@echo off
setlocal
cd /d "%~dp0"
title JARVIS - GPU assisted local service
set "JARVIS_GPU=1"
python -B server.py %*
if errorlevel 1 pause
