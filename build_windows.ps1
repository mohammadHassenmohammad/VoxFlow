# Build script for VoxFlow Windows executable and optional Inno Setup installer
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at $Py. Run: python -m venv .venv"
}

Write-Host "[1/4] Generating VoxFlow application icon..." -ForegroundColor Cyan
& $Py -c "import os; os.environ.setdefault('QT_QPA_PLATFORM','offscreen'); from pathlib import Path; from PySide6.QtWidgets import QApplication; from voxflow.ui.icons import ensure_ico_file; app = QApplication([]); p = ensure_ico_file(Path('assets/icons/voxflow.ico')); print('Icon written:', p)"

Write-Host "[2/4] Ensuring PyInstaller is installed in .venv..." -ForegroundColor Cyan
& $Py -m pip show pyinstaller *> $null
if ($LASTEXITCODE -ne 0) {
    & $Py -m pip install "pyinstaller>=6.10.0"
}

Write-Host "[3/4] Building dist\VoxFlow\VoxFlow.exe with PyInstaller..." -ForegroundColor Cyan
& $Py -m PyInstaller --noconfirm --clean voxflow.spec

$DistDir = Join-Path $Root "dist\VoxFlow"
if (Test-Path $DistDir) {
    $Bytes = (Get-ChildItem -Path $DistDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $MB = [math]::Round($Bytes / 1MB, 1)
    Write-Host "Build complete! Uncompressed folder size: $MB MB" -ForegroundColor Green
}

Write-Host "[4/4] Checking for Inno Setup 6 (ISCC.exe)..." -ForegroundColor Cyan
$Iscc = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($Iscc) {
    & $Iscc "installer\voxflow.iss"
    $InstFile = Get-ChildItem -Path "dist\installer\VoxFlow-Setup-*.exe" | Select-Object -First 1
    if ($InstFile) {
        $InstMB = [math]::Round($InstFile.Length / 1MB, 1)
        Write-Host "Installer built: $($InstFile.FullName) ($InstMB MB)" -ForegroundColor Green
    }
} else {
    Write-Host "Inno Setup 6 not found. Install it from https://jrsoftware.org/isinfo.php then run:" -ForegroundColor Yellow
    Write-Host '  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\voxflow.iss'
}

