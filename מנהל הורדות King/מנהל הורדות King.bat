@echo off
chcp 65001 >nul
where pythonw >nul 2>nul
if errorlevel 1 (
  python "%~dp0king_downloader.pyw"
) else (
  start "" pythonw "%~dp0king_downloader.pyw"
)
