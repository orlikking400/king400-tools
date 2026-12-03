@echo off
chcp 65001 >nul
py "%~dp0convert_mp3.py" %*
echo.
pause
