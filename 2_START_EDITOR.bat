@echo off
rem EBSD Phase Corrector - start the editor. Keep this window open while you work.
rem You can also drag a .ctf or .ang file onto this file to open it straight away.
setlocal
cd /d "%~dp0"
title EBSD Phase Corrector - KEEP THIS WINDOW OPEN while you work
set "PY=%~dp0offline\python\python.exe"
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0src"

if not exist "%PY%" (
  echo.
  echo  ERROR: offline\python\python.exe was not found. Extract the whole zip and run 1_INSTALL.bat first.
  goto :fail
)
"%PY%" -c "import numpy, PIL, fastapi, uvicorn, python_multipart" >nul 2>&1
if errorlevel 1 (
  echo.
  echo  The tool is not installed yet. Double-click 1_INSTALL.bat first.
  goto :fail
)

echo.
echo  ============================================================
echo   EBSD Phase Corrector
echo   Your web browser opens at   http://127.0.0.1:5080/
echo   If it does not, open a browser and type that address.
echo.
echo   KEEP THIS WINDOW OPEN while you work.
echo   To stop the tool: close this window (or press Ctrl+C).
echo  ============================================================
echo.
"%PY%" -m ebsd_phasefix serve %*
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo  The editor stopped with an error. Copy all the text in this window and
echo  follow "If you are stuck" in GETTING_STARTED_WINDOWS.md
echo.
pause
exit /b 1
