$ErrorActionPreference = "Stop"

& ".\build\build_exe.ps1"

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& ".\installer\build_installer.ps1"

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "============================================"
Write-Host "Viral Radar V0.15.1 listo"
Write-Host "============================================"
Write-Host ""
Write-Host ".\installer\output\ViralRadar-Setup.exe"
