@echo off
chcp 65001 >nul
cd /d "%~dp0"
title התקנה ראשונה - מסיר קולות
echo ================================================
echo    מסיר קולות - התקנה ראשונה (פעם אחת בלבד)
echo ================================================
echo.
where python >nul 2>&1
if errorlevel 1 (
  echo מתקין Python...
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  echo.
  echo Python הותקן. סגור את החלון והפעל את הקובץ הזה שוב.
  pause
  exit /b
)
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo מתקין ffmpeg...
  winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
)
python -m pip install --upgrade pip
nvidia-smi >nul 2>&1
if errorlevel 1 (
  echo.
  echo לא נמצא כרטיס NVIDIA - מתקין גרסת מעבד ^(CPU^)
  python -m pip install "audio-separator[cpu]" yt-dlp librosa
) else (
  echo.
  echo נמצא כרטיס NVIDIA - מתקין גרסת GPU ^(יותר מהירה בהרבה^)
  python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
  python -m pip install "audio-separator[gpu]" yt-dlp librosa
)
echo.
python -c "import torch;print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'לא זמין - יעבוד על המעבד')"
echo.
echo ================================================
echo   ההתקנה הסתיימה! עכשיו פותחים את "מסיר קולות.bat"
echo   בהפרדה הראשונה המודל יורד (כמה דקות, פעם אחת).
echo ================================================
pause
