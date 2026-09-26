@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\installer\build_installer.ps1"
set ERR=%ERRORLEVEL%
if not "%ERR%"=="0" (
    echo.
    echo Build installer fallo con codigo %ERR%.
    pause
)
exit /b %ERR%
