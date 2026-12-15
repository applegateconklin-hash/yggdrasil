param(
    [switch]$NoBrowser,
    [ValidateRange(1, 65535)][int]$Port = 8765
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $python = 'py'
        $interpreterArgs = @('-3')
    } else {
        $python = 'python'
        $interpreterArgs = @()
    }
    $worldArgs = @('-m', 'yggdrasil', '--port', $Port)
    if (-not $NoBrowser) { $worldArgs += '--open' }
    & $python @interpreterArgs @worldArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
