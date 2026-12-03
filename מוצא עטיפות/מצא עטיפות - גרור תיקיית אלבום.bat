@echo off
chcp 65001 >nul
py "%~dp0find_covers.py" %*
echo.
pause
