param(
    [string]$PythonExe = "",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

if (-not $PythonExe) {
    $venvPy = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { $PythonExe = $venvPy } else { $PythonExe = "python" }
}

if (-not $SkipFrontend) {
    Write-Host "[1/4] Building Vue frontend..."
    Push-Location (Join-Path $Root "web")
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    Pop-Location
}

Write-Host "[2/4] Verifying PyInstaller..."
& $PythonExe -m PyInstaller --version
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 未安装，请先运行: $PythonExe -m pip install -r requirements-desktop.txt"
}

$DistRoot = Join-Path $Root "output\desktop\windows"
$WorkRoot = Join-Path $Root "build\pyinstaller-win"
if (Test-Path $DistRoot) { Remove-Item -Recurse -Force $DistRoot }
if (Test-Path $WorkRoot) { Remove-Item -Recurse -Force $WorkRoot }

Write-Host "[3/4] Running PyInstaller (lightweight bundle)..."
& $PythonExe -m PyInstaller --noconfirm --clean --distpath $DistRoot --workpath $WorkRoot (Join-Path $Root "build\cet_workbench.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$Version = (& $PythonExe -c "from exam_workbench.version import APP_VERSION; print(APP_VERSION)").Trim()
$BundleDir = Join-Path $DistRoot "CET-Workbench"
$ZipPath = Join-Path $DistRoot "CET-Workbench-v$Version-Windows-x64.zip"

Write-Host "[4/4] Archiving portable Windows package: $ZipPath"
Compress-Archive -Path $BundleDir -DestinationPath $ZipPath -Force

Write-Host "Done!"
Write-Host "  Executable : $(Join-Path $BundleDir 'CET-Workbench.exe')"
Write-Host "  PortableZip: $ZipPath"
