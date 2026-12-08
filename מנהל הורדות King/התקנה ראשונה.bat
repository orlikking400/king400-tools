@echo off
chcp 65001 >nul
echo ===== התקנה ראשונה: מנהל הורדות King =====
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo Python לא מותקן. נפתח דף ההורדה - בהתקנה מסמנים "Add python.exe to PATH".
  start "" https://www.python.org/downloads/
  pause
  exit /b
)
echo ✓ Python מותקן
echo מתקין רכיב הצפנה בשביל הורדות מ-MEGA...
python -m pip install --user --quiet --disable-pip-version-check cryptography
if errorlevel 1 (echo ⚠ ההתקנה של רכיב ההצפנה נכשלה - הורדות רגילות יעבדו, MEGA לא.) else (echo ✓ רכיב ההצפנה מותקן)
echo.
echo עכשיו מתקינים את התוסף ל-Edge:
echo   1. נפתח edge://extensions - מדליקים Developer mode
echo   2. Load unpacked - בוחרים את התיקייה "תוסף ל-Edge"
echo.
explorer "%~dp0תוסף ל-Edge"
start "" msedge edge://extensions
echo סיום. עכשיו אפשר להשתמש בכלי.
pause
