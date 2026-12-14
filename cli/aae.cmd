@echo off
setlocal
python "%~dp0aae.py" %*
exit /b %ERRORLEVEL%
