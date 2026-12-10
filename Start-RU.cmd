@echo off
setlocal
call "%~dp0start-common.cmd" RU %*
exit /b %errorlevel%
