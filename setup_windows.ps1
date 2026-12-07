# Instala/repara o ambiente: .venv + dependencias + Chromium do Playwright.
# Uso: clique direito > "Executar com PowerShell"  (ou chamado pelo Iniciar_Monitor_Precos.bat)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$py = $null
foreach ($c in @(@("py", "-3"), @("python"), @("python3"))) {
    if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
        & $c[0] $c[1..($c.Length)] -c "import sys; assert sys.version_info >= (3, 9)" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $c; break }
    }
}
if (-not $py) {
    Write-Host "Python 3.9+ nao encontrado. Instale em https://www.python.org/downloads/ (marque 'Add python.exe to PATH') e rode novamente." -ForegroundColor Red
    exit 1
}

# Venv copiado de outro PC fica quebrado (aponta para outro Python): recria.
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPy) {
    & $venvPy -c "import sys" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Ambiente .venv invalido neste computador. Recriando..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force (Join-Path $PSScriptRoot ".venv")
    }
}

& $py[0] $py[1..($py.Length)] setup_env.py
if ($LASTEXITCODE -ne 0) { Write-Host "Falha no setup." -ForegroundColor Red; exit 1 }
Write-Host "Ambiente pronto." -ForegroundColor Green
