@echo off
setlocal
call "%~dp0start-common.cmd" EN %*
exit /b %errorlevel%
