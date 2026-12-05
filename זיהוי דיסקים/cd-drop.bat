@echo off
chcp 65001 >nul
rem Double-click: waits for discs and identifies every disc you insert.
rem Drag a folder of ripped songs (Track 1, 2...) onto this file: renames and tags them.
python "%~dp0identify_cd.py" %*
pause
