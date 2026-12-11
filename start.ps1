param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Get-Command python -ErrorAction SilentlyContinue) { & python server.py --port $Port }
    else { & py -3 server.py --port $Port }
    exit $LASTEXITCODE
} finally { Pop-Location }

