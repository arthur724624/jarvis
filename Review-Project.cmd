@echo off
setlocal
cd /d "%~dp0"
if not exist "tools\project\node_modules\playwright-core" (
  call npm.cmd ci --prefix tools/project --ignore-scripts --no-audit --no-fund
  if errorlevel 1 exit /b 1
)
node tools/project/review.mjs
pause
