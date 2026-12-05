@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title מסיר קולות
set "ENV=%LOCALAPPDATA%\king400\vr-env"
set "VPY=%ENV%\Scripts\python.exe"
set "VPYW=%ENV%\Scripts\pythonw.exe"
set "LOG=%~dp0install-log.txt"

rem ---- אם הכול מותקן ותקין: פשוט פותחים
if not exist "%VPY%" goto install
set "NEEDGPU=0"
nvidia-smi >nul 2>&1
if not errorlevel 1 set "NEEDGPU=1"
"%VPY%" -c "import sys, audioread, torch; from audio_separator.separator import Separator; sys.exit(0 if (torch.cuda.is_available() or '%NEEDGPU%'=='0') else 1)" >nul 2>&1
if not errorlevel 1 goto run

rem ---- משהו חסר / המנוע בלי כרטיס מסך: מתקנים בלי למחוק הכול
cls
echo ==========================================================
echo    מסיר קולות - משלים רכיבים חסרים (פעם אחת)
echo    עם כרטיס מסך זה בערך 3GB, בין 5 ל-15 דקות. רק לחכות.
echo ==========================================================
echo תיקון %date% %time% > "%LOG%"
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*vocal_remover.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
call :getuv
if not defined UV goto fail
if "%NEEDGPU%"=="0" goto repcpu
echo [1/2] מוריד את המנוע לכרטיס המסך...
%UV% pip install --python "%VPY%" --reinstall torch torchaudio --index-url https://download.pytorch.org/whl/cu128 >> "%LOG%" 2>&1
if errorlevel 1 goto fail
echo [2/2] משלים רכיבים...
%UV% pip install --python "%VPY%" "audio-separator[gpu]" audioread soundfile yt-dlp librosa >> "%LOG%" 2>&1
if errorlevel 1 goto fail
goto check
:repcpu
echo משלים רכיבים...
%UV% pip install --python "%VPY%" "audio-separator[cpu]" audioread soundfile yt-dlp librosa >> "%LOG%" 2>&1
if errorlevel 1 goto fail
goto check

:install
cls
echo ==========================================================
echo    מסיר קולות - מתקין את מה שחסר (רק בפעם הראשונה)
echo    לא צריך לעשות כלום, רק לחכות. אפשר ללכת לשתות קפה.
echo ==========================================================
echo.
echo התקנה %date% %time% > "%LOG%"
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*vocal_remover.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

echo [1/4] מכין כלי התקנה...
call :getuv
if not defined UV goto fail

:uvok
echo [2/4] מתקין Python 3.12 נפרד, רק לתוכנה הזו (לא נוגע ב-Python שלך)...
if exist "%ENV%" rmdir /s /q "%ENV%"
%UV% venv --python 3.12 "%ENV%" >> "%LOG%" 2>&1
if not exist "%VPY%" goto fail

where ffmpeg >nul 2>&1
if not errorlevel 1 goto ffok
echo       מתקין גם ffmpeg...
winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
:ffok

nvidia-smi >nul 2>&1
if errorlevel 1 goto cpu
echo [3/4] מתקין את מנוע ההפרדה לכרטיס המסך (כ-3GB, בין 5 ל-15 דקות)...
%UV% pip install --python "%VPY%" torch torchaudio --index-url https://download.pytorch.org/whl/cu128 >> "%LOG%" 2>&1
if errorlevel 1 goto fail
%UV% pip install --python "%VPY%" "audio-separator[gpu]" audioread soundfile yt-dlp librosa >> "%LOG%" 2>&1
if errorlevel 1 goto fail
goto check

:cpu
echo [3/4] אין כרטיס NVIDIA - מתקין את מנוע ההפרדה למעבד...
%UV% pip install --python "%VPY%" "audio-separator[cpu]" audioread soundfile yt-dlp librosa >> "%LOG%" 2>&1
if errorlevel 1 goto fail

:check
echo [4/4] בודק...
"%VPY%" -c "import audioread, torch; from audio_separator.separator import Separator; print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU', torch.__version__)" >> "%LOG%" 2>&1
if errorlevel 1 goto fail
echo.
echo   ✓ הכול מותקן! פותח את התוכנה...
echo הצליח >> "%LOG%"
timeout /t 3 >nul

:run
start "" "%VPYW%" "%~dp0vocal_remover.py" %*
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

:fail
echo.
echo ==========================================================
echo   משהו לא הצליח בהתקנה.
echo   פשוט תכתוב ל-Claude "בדוק את הלוג" - הוא יקרא את
echo   הקובץ install-log.txt שבתיקייה ויתקן.
echo ==========================================================
echo נכשל >> "%LOG%"
pause
exit /b
