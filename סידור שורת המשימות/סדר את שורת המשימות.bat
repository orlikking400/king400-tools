@echo off
chcp 65001 >nul
python "%~dp0sort_taskbar.py"
echo.
choice /c YN /m "Apply this order to the taskbar"
if errorlevel 2 goto end
python "%~dp0sort_taskbar.py" --apply
:end
echo.
pause
