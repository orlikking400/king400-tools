@echo off
chcp 65001 >nul
py "%~dp0clean_subs.py" %*
echo.
pause
