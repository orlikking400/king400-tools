@echo off
chcp 65001 >nul
for %%F in (%*) do (
  echo.
  echo === %%~nxF ===
  python "%~dp0burnsub.py" "%%~F"
)
echo.
echo Done.
pause
