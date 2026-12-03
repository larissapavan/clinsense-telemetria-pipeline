$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    docker compose down -v --remove-orphans
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host '=== Verificação: docker ps ==='
    docker ps
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host '=== Verificação: docker volume ls ==='
    docker volume ls
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
