@echo off
rem Double-click to install the "peopleschart" command.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "RESULT=%errorlevel%"
pause
exit /b %RESULT%
