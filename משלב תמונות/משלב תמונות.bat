@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title משלב תמונות
set "ENV=%LOCALAPPDATA%\king400\photo-env"
set "VPY=%ENV%\Scripts\python.exe"
set "VPYW=%ENV%\Scripts\pythonw.exe"
set "LOG=%~dp0install-log.txt"

if not exist "%VPY%" goto install
"%VPY%" -c "import rembg, PIL" >nul 2>&1
if errorlevel 1 goto install
goto run

:install
cls
echo ==========================================================
echo    משלב תמונות - התקנה ראשונה (פעם אחת, כמה דקות)
echo    לא צריך לעשות כלום, רק לחכות.
echo ==========================================================
echo התקנה %date% %time% > "%LOG%"
echo [1/3] מכין כלי התקנה...
call :getuv
if not defined UV goto fail
echo [2/3] מתקין Python נפרד לתוכנה הזו...
if not exist "%VPY%" %UV% venv --python 3.12 "%ENV%" >> "%LOG%" 2>&1
if not exist "%VPY%" goto fail
echo [3/3] מתקין את מנוע הסרת הרקע...
%UV% pip install --python "%VPY%" "rembg[cpu]" pillow >> "%LOG%" 2>&1
if errorlevel 1 goto fail
"%VPY%" -c "import rembg, PIL" >> "%LOG%" 2>&1
if errorlevel 1 goto fail
echo.
echo   ✓ מוכן! פותח את התוכנה...
timeout /t 2 >nul

:run
start "" "%VPYW%" "%~dp0photo_combiner.py"
exit /b

:fail
echo.
echo   משהו לא הצליח. כתוב ל-Claude "בדוק את הלוג" (install-log.txt).
pause
exit /b

:getuv
set "UV="
python -m uv --version >> "%LOG%" 2>&1
if not errorlevel 1 set "UV=python -m uv"
if defined UV exit /b
python -m pip install --user -U uv >> "%LOG%" 2>&1
python -m uv --version >> "%LOG%" 2>&1
if not errorlevel 1 set "UV=python -m uv"
if defined UV exit /b
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe" set "UV="%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe""
if defined UV exit /b
winget install -e --id astral-sh.uv --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe" set "UV="%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe""
exit /b
