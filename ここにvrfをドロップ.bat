@echo off
rem VRF Karute - drag and drop .vrf file(s) onto this .bat file.
rem Drop multiple files at once to also build an overall summary.
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if "%~1"=="" (
  app\python\python.exe app\scripts\run.py
  pause
  exit /b 1
)
app\python\python.exe app\scripts\run.py %*
if errorlevel 1 (
  echo.
  echo An error occurred. Please check the messages above.
  pause
  exit /b 1
)
echo.
echo Done. You can close this window.
pause
