$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Exe = Join-Path $Root "dist\ViralRadar\ViralRadar.exe"

if (-not (Test-Path $Exe)) {
    throw "Primero ejecuta build\build_exe.ps1"
}

$Runtime = Join-Path $Root "runtime\llama-server.exe"

if (-not (Test-Path $Runtime)) {
    Write-Warning "No encontre runtime\llama-server.exe."
    Write-Warning "La instalacion rapida necesita el runtime."
    Write-Warning "Copia el paquete completo de llama.cpp antes de compilar el Setup."
}

$Candidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)

$ISCC = $null

foreach ($Candidate in $Candidates) {
    if (Test-Path $Candidate) {
        $ISCC = $Candidate
        break
    }
}

if (-not $ISCC) {
    throw @"
No encontre Inno Setup 6.

Instalalo y vuelve a ejecutar este script.
Sitio oficial:
https://jrsoftware.org/isdl.php
"@
}

Write-Host ""
Write-Host "=== Viral Radar V0.15.1 - Build Installer ==="
Write-Host ""

& $ISCC "installer\ViralRadar.iss"

if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup fallo."
}

Write-Host ""
Write-Host "[OK] Instalador generado:"
Write-Host "  $Root\installer\output\ViralRadar-Setup.exe"
Write-Host ""
Write-Host "El instalador NO incluye ningun GGUF."
