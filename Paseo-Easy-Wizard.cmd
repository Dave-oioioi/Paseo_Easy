@echo off
setlocal
call "%~dp0Paseo-Easy.cmd" --mode wizard %*
exit /b %errorlevel%
