@echo off
chcp 65001 >nul
rem  Double-click: scan the MEGA account and open the report.
rem  Drag mega_delete_list.txt onto this file: dry run, then move the listed files to the MEGA Rubbish Bin.
if "%~1"=="" goto scan

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0MegaCleaner.ps1" -DeleteList "%~1"
echo.
choice /c YN /m "Move these files to the MEGA Rubbish Bin now"
if errorlevel 2 goto end
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0MegaCleaner.ps1" -DeleteList "%~1" -Execute
goto end

:scan
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0MegaCleaner.ps1"

:end
echo.
pause
