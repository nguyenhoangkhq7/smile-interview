param(
    [string]$Python = "python",
    [string]$Docker = "docker",
    [ValidateRange(1, 65535)][int]$Port = 18090,
    [ValidateSet(1, 2)][int]$Workers = 2
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $root "code-runner"
$pythonExe = (Get-Command $Python -ErrorAction Stop).Source
$dockerCommand = Get-Command $Docker -ErrorAction SilentlyContinue
if ($dockerCommand) {
    $dockerExe = $dockerCommand.Source
} else {
    $dockerExe = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe"
    if (-not (Test-Path -LiteralPath $dockerExe)) { throw "Docker CLI not found" }
}

if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already listening"
}
& $pythonExe -c "import fastapi, uvicorn"
if ($LASTEXITCODE -ne 0) { throw "Install code-runner/requirements.txt in the selected Python environment" }

$image = "smile-sandbox-job:local"
$dockerContext = "desktop-linux"
& $dockerExe --context $dockerContext build --target compiled --tag $image $runner
if ($LASTEXITCODE -ne 0) { throw "Sandbox job image build failed" }
$imageId = & $dockerExe --context $dockerContext image inspect --format "{{.Id}}" $image
if ($LASTEXITCODE -ne 0) { throw "Could not identify the sandbox job image" }

$env:CODE_RUNNER_ISOLATION = "docker"
$env:CODE_RUNNER_DOCKER_BIN = $dockerExe
$env:CODE_RUNNER_DOCKER_CONTEXT = $dockerContext
$env:CODE_RUNNER_JOB_IMAGE = $imageId
$env:CODE_RUNNER_COMPILED = "true"
$env:CODE_RUNNER_EXECUTION_WORKERS = "$Workers"
$env:CODE_RUNNER_ASYNC_PREVIEWS = "48"
$logs = Join-Path $root "artifacts\local-isolated-sandbox"
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$start = @{
    FilePath = $pythonExe
    WorkingDirectory = $runner
    ArgumentList = @("-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", "$Port")
    WindowStyle = "Hidden"
    PassThru = $true
    RedirectStandardOutput = Join-Path $logs "controller.stdout.log"
    RedirectStandardError = Join-Path $logs "controller.stderr.log"
}
$process = Start-Process @start
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    if ($process.HasExited) { throw "Sandbox controller exited. See $logs" }
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
        if ($health.execution_mode -eq "docker") {
            $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen
            $listener.OwningProcess | Set-Content -LiteralPath (Join-Path $logs "controller.pid")
            Write-Output "Isolated sandbox listening on http://127.0.0.1:$Port (PID $($listener.OwningProcess))"
            return
        }
    } catch {
        Start-Sleep -Milliseconds 250
    }
}
if (-not $process.HasExited) { Stop-Process -Id $process.Id }
throw "Sandbox controller did not become ready. See $logs"
