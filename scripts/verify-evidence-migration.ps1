$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$containerName = 'codex-evidence-test-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$testPassword = [guid]::NewGuid().ToString('N')
try {
    docker run --detach --rm --network none --name $containerName --env "POSTGRES_PASSWORD=$testPassword" postgres:17 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not start isolated PostgreSQL' }
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        docker exec $containerName pg_isready -h 127.0.0.1 -U postgres *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'PostgreSQL did not become ready' }
    $migrationDir = Join-Path $repoRoot 'backend/src/main/resources/db/migration'
    $baseline = Get-ChildItem -LiteralPath $migrationDir -Filter 'B*.sql' -File |
        Sort-Object { [int]($_.Name -replace '^B(\d+)__.*$', '$1') } -Descending |
        Select-Object -First 1
    if (-not $baseline) { throw 'Flyway baseline was not found' }
    $baselineVersion = [int]($baseline.Name -replace '^B(\d+)__.*$', '$1')
    $laterMigrations = Get-ChildItem -LiteralPath $migrationDir -Filter 'V*.sql' -File |
        Where-Object { [int]($_.Name -replace '^V(\d+)__.*$', '$1') -gt $baselineVersion } |
        Sort-Object { [int]($_.Name -replace '^V(\d+)__.*$', '$1') } |
        ForEach-Object { $_.FullName }
    $files = @($baseline.FullName) + @($laterMigrations) +
        @(Join-Path $repoRoot 'backend/src/test/resources/consolidated-3nf-schema-assertions.sql')
    foreach ($file in $files) {
        Get-Content -Raw -LiteralPath $file | docker exec -i $containerName psql -U postgres -v ON_ERROR_STOP=1
        if ($LASTEXITCODE -ne 0) { throw "Migration validation failed: $file" }
    }
    Write-Output "PostgreSQL 17 baseline $($baseline.Name) and 3NF constraints passed."
} finally {
    docker rm --force $containerName | Out-Null
}
