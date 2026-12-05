@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYW=%LOCALAPPDATA%\king400\vr-env\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
echo מסיר קולות פועל ברקע גם בשביל האפליקציה בטלפון.
echo כדי לסגור: בתוכנה, למטה בתפריט הצד, "סגור את התוכנה".
start "" "%PYW%" vocal_remover.py --stay %*
timeout /t 4 >nul
