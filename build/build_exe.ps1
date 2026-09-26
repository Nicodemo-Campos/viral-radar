$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "No encontre .venv\Scripts\python.exe. Crea o activa tu entorno primero."
}

Write-Host ""
Write-Host "=== Viral Radar V0.15.1 - Build EXE ==="
Write-Host ""

# Never pass local credentials/settings to the build process.
$env:YOUTUBE_API_KEY = ""
$env:VIRAL_RADAR_GGUF_MODEL = ""
$env:VIRAL_RADAR_CONFIG_DIR = ""

& $Python -m pip install -r requirements-build.txt

if ($LASTEXITCODE -ne 0) {
    throw "Fallo la instalacion de dependencias de build."
}

Remove-Item -Recurse -Force "build\pyinstaller-work" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "dist\ViralRadar" -ErrorAction SilentlyContinue

& $Python -m PyInstaller `
    --clean `
    --noconfirm `
    --workpath "build\pyinstaller-work" `
    --distpath "dist" `
    "build\ViralRadar.spec"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller fallo."
}

& $Python "build\audit_build.py" "dist\ViralRadar"

if ($LASTEXITCODE -ne 0) {
    throw "La auditoria del build fallo."
}

Write-Host ""
Write-Host "[OK] EXE generado:"
Write-Host "  $Root\dist\ViralRadar\ViralRadar.exe"
Write-Host ""
Write-Host "Este build NO incluye:"
Write-Host "  - tu API key"
Write-Host "  - .env"
Write-Host "  - settings.json"
Write-Host "  - viral.db"
Write-Host "  - modelos .gguf"
