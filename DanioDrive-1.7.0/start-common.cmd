@echo off
setlocal
pushd "%~dp0" || exit /b 1
if /i not "%~1"=="EN" if /i not "%~1"=="RU" goto failed
if exist ".venv\Scripts\python.exe" goto check
echo Preparing DanioDrive. Windows x64, Python 3.14 and Tcl/Tk are required.
py -3.14 -m venv .venv
if errorlevel 1 goto failed
:check
".venv\Scripts\python.exe" -B launch.py --check "%~1"
if not errorlevel 1 goto run
echo Installing the packages listed in %~1\requirements.txt ...
".venv\Scripts\python.exe" -m ensurepip --upgrade
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r "%~1\requirements.txt"
if errorlevel 1 goto failed
:run
".venv\Scripts\python.exe" -B launch.py %*
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo DanioDrive could not start. Read the message above and see README.md.
pause
popd
exit /b 1
