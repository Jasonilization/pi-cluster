@echo off
rem ATLAS easy installer for Windows - double-click to run.
rem Extra arguments are passed to the setup wizard, e.g.: install.bat --yes --port 8840
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "EXITCODE=%ERRORLEVEL%"
echo.
if "%EXITCODE%"=="0" (
  echo ATLAS setup finished. Run start-atlas.bat to launch it.
) else (
  echo ATLAS setup stopped with exit code %EXITCODE%. See docs\INSTALL.md for help.
)
pause
exit /b %EXITCODE%
