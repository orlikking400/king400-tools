@echo off
chcp 65001 >nul
cd /d "%~dp0"
where pythonw >nul 2>&1 || (echo Python לא מותקן. הפעל קודם את "התקנה ראשונה.bat" & pause & exit /b)
start "" pythonw vocal_remover.py %*
