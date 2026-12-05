@echo off
title Close All + Background
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0close_all.ps1" -Background
timeout /t 4 >nul
