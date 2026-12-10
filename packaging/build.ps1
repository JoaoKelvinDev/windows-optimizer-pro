# Gera o executável do Windows Optimizer Pro (Etapa 6A).
#   1. compila a interface (ui\dist\index.html)
#   2. empacota com PyInstaller em packaging\dist\WindowsOptimizerPro\
#   3. roda o autoteste do executável (--self-check) numa pasta de dados temporária
#   4. com -Installer: gera o instalador com o Inno Setup 6 em packaging\Output\ (Etapa 6B)
# Uso (na raiz do projeto):  powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-SkipUi] [-Installer]
param([switch]$SkipUi, [switch]$Installer)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "engine\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Ambiente do motor não encontrado: $python" }

if (-not $SkipUi) {
    Write-Host "== Interface (npm run build)"
    Push-Location (Join-Path $root "ui")
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build falhou ($LASTEXITCODE)" }
    } finally { Pop-Location }
}

Write-Host "== PyInstaller"
& $python -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $PSScriptRoot "dist") `
    --workpath (Join-Path $PSScriptRoot "build") `
    (Join-Path $PSScriptRoot "wop.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou ($LASTEXITCODE)" }

$app = Join-Path $PSScriptRoot "dist\WindowsOptimizerPro"
$exe = Join-Path $app "WindowsOptimizerPro.exe"

Write-Host "== Autoteste do executável"
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("wop_selfcheck_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    $out = Join-Path $tmp "selfcheck.json"
    $p = Start-Process -FilePath $exe -ArgumentList @("--self-check", "`"$out`"", "--data-dir", "`"$tmp\data`"") -Wait -PassThru
    if (-not (Test-Path $out)) { throw "O autoteste não gerou resultado (código $($p.ExitCode))" }
    $r = Get-Content $out -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($c in $r.checks) { if (-not $c.ok) { Write-Host ("   FALHOU " + $c.name + ": " + $c.detail) } }
    if (-not $r.ok) { throw "Autoteste falhou (código $($p.ExitCode))" }
    Write-Host ("   OK: " + $r.checks.Count + " verificações, versão " + $r.version)
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}

$bytes = (Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("== Pronto: {0} ({1:N1} MB)" -f $exe, ($bytes / 1MB))

if ($Installer) {
    Write-Host "== Instalador (Inno Setup)"
    $iscc = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 não encontrado (winget install JRSoftware.InnoSetup)" }
    $version = $r.version
    & $iscc /Q "/DAppVersion=$version" (Join-Path $PSScriptRoot "installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup falhou ($LASTEXITCODE)" }
    $setup = Join-Path $PSScriptRoot "Output\WindowsOptimizerPro-Setup-$version.exe"
    Write-Host ("== Instalador: {0} ({1:N1} MB)" -f $setup, ((Get-Item $setup).Length / 1MB))
}
