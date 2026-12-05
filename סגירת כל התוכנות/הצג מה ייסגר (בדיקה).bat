@echo off
title Close All - preview
echo This only SHOWS what would be closed. Nothing is closed.
echo.
echo === Open programs ===
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0close_all.ps1" -WhatIf
echo.
echo === Including background programs ===
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0close_all.ps1" -Background -WhatIf
pause
