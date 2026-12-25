@echo off
setlocal
cd /d "%~dp0"
if not exist ".local-ai" mkdir ".local-ai"
set "compiler=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%compiler%" set "compiler=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist ".local-ai\JarvisDesktop.exe" goto build
for /f %%i in ('powershell.exe -NoProfile -NonInteractive -Command "if ((Get-Item -LiteralPath DesktopHud.cs).LastWriteTimeUtc -le (Get-Item -LiteralPath .local-ai\JarvisDesktop.exe).LastWriteTimeUtc) { 'ready' }"') do if "%%i"=="ready" goto launch
:build
"%compiler%" /nologo /target:winexe /codepage:65001 /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:.local-ai\JarvisDesktop.exe DesktopHud.cs
if errorlevel 1 (
  pause
  exit /b 1
)
:launch
start "" ".local-ai\JarvisDesktop.exe"
