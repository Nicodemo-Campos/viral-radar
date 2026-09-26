@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\BUILD_V0.15.ps1"
set ERR=%ERRORLEVEL%
if not "%ERR%"=="0" (
    echo.
    echo Build completo fallo con codigo %ERR%.
    pause
)
exit /b %ERR%
