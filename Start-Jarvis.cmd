@echo off
setlocal
cd /d "%~dp0"
title JARVIS - Local Service
python -B server.py
if errorlevel 1 pause
