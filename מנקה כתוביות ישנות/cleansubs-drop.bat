@echo off
chcp 65001 >nul
python "%~dp0clean_old_subs.py" %*
