@echo off
chcp 65001 >nul
python "%~dp0add_credit.py" %*
echo.
echo Done.
pause
