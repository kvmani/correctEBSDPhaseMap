@echo off
rem EBSD Phase Corrector - one-time installation. Works without internet.
rem It uses the Python and the packages shipped in the "offline" folder of the release zip.
setlocal
cd /d "%~dp0"
title EBSD Phase Corrector - installation
set "PY=%~dp0offline\python\python.exe"
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

if not exist "%PY%" (
  echo.
  echo  ERROR: offline\python\python.exe was not found.
  echo  1. Make sure you extracted the WHOLE zip: right-click the zip, "Extract All...".
  echo  2. Double-click 1_INSTALL.bat INSIDE the extracted folder, not inside the zip.
  echo  3. This copy may come from GitHub, without the offline folder. Use the release zip.
  goto :fail
)

echo.
echo  Step 1 of 2: installing the packages the tool needs (no internet needed)...
echo.
"%PY%" -m pip install --no-index --find-links "%~dp0offline\wheelhouse" --no-warn-script-location --disable-pip-version-check -r "%~dp0requirements-lock.txt"
if errorlevel 1 goto :fail

echo.
echo  Step 2 of 2: checking that the tool can read the practice file...
echo.
set "PYTHONPATH=%~dp0src"
"%PY%" -m ebsd_phasefix info "%~dp0tests\data\real\si_sic_crop.ctf"
if errorlevel 1 goto :fail

echo.
echo  ============================================================
echo   SUCCESS. The installation is finished.
echo   Next: double-click 2_START_EDITOR.bat
echo  ============================================================
echo.
pause
exit /b 0

:fail
echo.
echo  ============================================================
echo   INSTALLATION FAILED.
echo   Select all the text in this window, copy it, and follow
echo   "If you are stuck" in GETTING_STARTED_WINDOWS.md
echo  ============================================================
echo.
pause
exit /b 1
