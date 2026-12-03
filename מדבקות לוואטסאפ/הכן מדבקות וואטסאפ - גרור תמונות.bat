@echo off
chcp 65001 >nul
py "%~dp0make_stickers.py" %*
echo.
pause
