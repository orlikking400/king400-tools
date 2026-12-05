@echo off
chcp 65001 >nul
cd /d "%~dp0"
title התקנה ראשונה - מסיר קולות
echo ================================================
echo    מסיר קולות - התקנה ראשונה (פעם אחת בלבד)
echo ================================================
echo.
echo התוכנה צריכה Python 3.12 (בגרסאות חדשות יותר עוד אין תמיכה בכרטיס מסך).
echo היא מותקנת בנפרד ולא נוגעת ב-Python שכבר יש לך.
echo.
set "ENV=%LOCALAPPDATA%\king400\vr-env"
set "PY312="

call :find312
if defined PY312 goto have312
echo מתקין Python 3.12...
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
call :find312
if defined PY312 goto have312
echo.
echo לא הצלחתי למצוא את Python 3.12 אחרי ההתקנה.
echo סגור את החלון והפעל את הקובץ הזה שוב.
pause
exit /b

:have312
echo Python 3.12: %PY312%
where ffmpeg >nul 2>&1
if errorlevel 1 winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements

if not exist "%ENV%\Scripts\python.exe" "%PY312%" -m venv "%ENV%"
if not exist "%ENV%\Scripts\python.exe" goto venvfail
set "VPY=%ENV%\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip

nvidia-smi >nul 2>&1
if errorlevel 1 goto cpu
echo.
echo נמצא כרטיס NVIDIA - מתקין גרסת GPU (כ-3GB, כמה דקות)
"%VPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
"%VPY%" -m pip install "audio-separator[gpu]" yt-dlp librosa
goto check

:cpu
echo.
echo לא נמצא כרטיס NVIDIA - מתקין גרסת מעבד (CPU)
"%VPY%" -m pip install "audio-separator[cpu]" yt-dlp librosa

:check
echo.
"%VPY%" -c "import audio_separator, torch; print('המנוע מותקן ✓'); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'לא זמין - יעבוד על המעבד')"
if errorlevel 1 goto fail
echo.
echo ================================================
echo   ההתקנה הסתיימה! סגור את "מסיר קולות" אם הוא פתוח,
echo   ופתח שוב את "מסיר קולות.bat".
echo   בהפרדה הראשונה המודל יורד (כמה דקות, פעם אחת).
echo ================================================
pause
exit /b

:fail
echo.
echo ההתקנה לא הצליחה. צלם את החלון הזה ושלח.
pause
exit /b

:venvfail
echo לא הצלחתי ליצור סביבה ב-%ENV%
pause
exit /b

:find312
for /f "delims=" %%P in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PY312=%%P"
if defined PY312 exit /b
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY312 exit /b
if exist "%ProgramFiles%\Python312\python.exe" set "PY312=%ProgramFiles%\Python312\python.exe"
exit /b
