@echo off
chcp 65001 >nul
cd /d "%~dp0"
where pythonw >nul 2>&1 || (echo Python is not installed & pause & exit /b)
start "" pythonw pixel_root.py
