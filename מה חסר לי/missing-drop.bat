@echo off
chcp 65001 >nul
python "%~dp0missing_subs.py" %*
