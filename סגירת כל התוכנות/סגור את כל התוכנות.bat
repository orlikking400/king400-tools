@echo off
title Close All
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0close_all.ps1"
timeout /t 3 >nul
