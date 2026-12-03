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
        'backend/src/main/resources/db/migration/V4__study_plans.sql',
        'backend/src/main/resources/db/migration/V5__jobs_notifications_and_admin.sql',
        'backend/src/main/resources/db/migration/V6__decouple_preparation_from_sessions.sql',
        'backend/src/test/resources/legacy-interview-json-fixture.sql',
        'backend/src/main/resources/db/migration/V13__remove_retired_interview_json_fields.sql',
        'backend/src/test/resources/legacy-interview-json-assertions.sql',
        'backend/src/main/resources/db/migration/V14__compact_blueprint_evidence.sql',
        'backend/src/main/resources/db/migration/V15__drop_duplicate_criterion_target_anchor.sql',
        'backend/src/test/resources/blueprint-evidence-storage-assertions.sql',
        'backend/src/test/resources/evidence-migration-assertions.sql'
    )
    foreach ($file in $files) {
        Get-Content -Raw -LiteralPath (Join-Path $repoRoot $file) | docker exec -i $containerName psql -U postgres -v ON_ERROR_STOP=1
        if ($LASTEXITCODE -ne 0) { throw "Migration validation failed: $file" }
    }
    Write-Output 'PostgreSQL 17 evidence migrations, blueprint storage, and 3NF constraints passed.'
} finally {
    docker rm --force $containerName | Out-Null
}
