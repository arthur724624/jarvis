@echo off
setlocal
cd /d "%~dp0"
if not exist ".local-ai\voice-models\campplus.onnx" (
  echo Please install the latest voice components first.
  pause
  exit /b 1
)
choice /c EDX /m "Enroll your own voice [E], remove saved voiceprint [D], exit [X]"
if errorlevel 3 exit /b
if errorlevel 2 (
  ".local-ai\voice\Scripts\python.exe" -B duplex.py --forget
) else (
  ".local-ai\voice\Scripts\python.exe" -B duplex.py --enroll
)
pause
