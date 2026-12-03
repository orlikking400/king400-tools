@echo off
chcp 65001 >nul
py "%~dp0sound_quality.py" %*
echo.
pause
