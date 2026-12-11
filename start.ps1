$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.work\uv-cache'
    $env:PYTHONUTF8 = '1'
    $uv = Join-Path $PSScriptRoot '.tools\uv\bin\uv.exe'
    if (-not (Test-Path -LiteralPath $uv)) {
        $uv = (Get-Command uv -ErrorAction Stop).Source
    }
    & $uv run --locked pdf-translater @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
