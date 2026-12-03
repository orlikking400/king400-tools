@echo off
chcp 65001 >nul
python "%~dp0find_dupes.py" %*
