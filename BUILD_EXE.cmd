@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\build\build_exe.ps1"
set ERR=%ERRORLEVEL%
if not "%ERR%"=="0" (
    echo.
    echo Build EXE fallo con codigo %ERR%.
    pause
)
exit /b %ERR%
