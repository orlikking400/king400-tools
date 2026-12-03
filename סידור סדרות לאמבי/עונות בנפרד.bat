@echo off
chcp 65001 >nul
python "%~dp0emby_organize.py" --split %*
