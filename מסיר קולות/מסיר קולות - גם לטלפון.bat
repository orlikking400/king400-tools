@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo מסיר קולות פועל ברקע גם בשביל האפליקציה בטלפון.
echo כדי לסגור: בתוכנה, למטה בתפריט הצד, "סגור את התוכנה".
start "" pythonw vocal_remover.py --stay %*
timeout /t 4 >nul
