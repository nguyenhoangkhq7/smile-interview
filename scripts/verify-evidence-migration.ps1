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
    $files = @(
        'backend/src/main/resources/db/migration/V1__identity_and_documents.sql',
        'backend/src/main/resources/db/migration/V2__application_profiles_and_rubrics.sql',
        'backend/src/main/resources/db/migration/V3__interview_sessions_and_evidence.sql',
        'backend/src/main/resources/db/migration/V4__study_plans_and_drills.sql',
        'backend/src/main/resources/db/migration/V5__jobs_notifications_admin_and_payloads.sql',
        'backend/src/main/resources/db/migration/V6__restore_interview_evidence_and_readiness.sql',
        'backend/src/main/resources/db/migration/V7__profile_source_checks.sql',
        'backend/src/main/resources/db/migration/V8__version_profile_interview_blueprints.sql',
        'backend/src/test/resources/consolidated-3nf-schema-assertions.sql'
    )
    foreach ($file in $files) {
        Get-Content -Raw -LiteralPath (Join-Path $repoRoot $file) | docker exec -i $containerName psql -U postgres -v ON_ERROR_STOP=1
        if ($LASTEXITCODE -ne 0) { throw "Migration validation failed: $file" }
    }
    Write-Output 'PostgreSQL 17 migrations (V1-V8, 40 tables, 0 JSONB) and 3NF constraints passed.'
} finally {
    docker rm --force $containerName | Out-Null
}
