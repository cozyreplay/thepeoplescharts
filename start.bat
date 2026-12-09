@echo off
rem Start The People's Charts on Windows. The first run sets everything up.
setlocal
cd /d "%~dp0"

set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip --version >nul 2>&1
if not errorlevel 1 goto install

set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto makevenv
set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto makevenv
echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
goto failed

:makevenv
echo Setting up, this takes a minute the first time...
%PY% -m venv --clear .venv
if errorlevel 1 goto failed

:install
"%VPY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed

"%VPY%" run.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo The People's Charts did not start. See the message above.
pause
exit /b 1
