param(
    [Parameter(Mandatory = $true)][ValidateSet('PERF01', 'PERF02')][string]$Scenario,
    [Parameter(Mandatory = $true)][string]$JMeter,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [Parameter(Mandatory = $true)][string]$FixtureDirectory,
    [string]$Collection = (Join-Path $PSScriptRoot '..\api\Smile-Interview.postman_collection.json'),
    [ValidateRange(1, 200)][int]$Users = 200
)

$ErrorActionPreference = 'Stop'
$JMeter = (Resolve-Path -LiteralPath $JMeter).Path
$Collection = (Resolve-Path -LiteralPath $Collection).Path
$OutputDirectory = [IO.Directory]::CreateDirectory($OutputDirectory).FullName
$FixtureDirectory = [IO.Directory]::CreateDirectory($FixtureDirectory).FullName
$profiles = Join-Path $FixtureDirectory 'profiles.csv'
$interviews = Join-Path $FixtureDirectory 'interviews.csv'
$name = "$Scenario-$Users"
$result = Join-Path $OutputDirectory "$name.jtl"
$html = Join-Path $OutputDirectory "$name-dashboard"
if ((Test-Path -LiteralPath $result) -or (Test-Path -LiteralPath $html)) {
    throw "Choose a fresh output directory for $name."
}

if ($Scenario -eq 'PERF01') {
    & node (Join-Path $PSScriptRoot 'prepare.mjs') drafts $Users $Collection $profiles
    $fixtures = $profiles
} else {
    & node (Join-Path $PSScriptRoot 'prepare.mjs') interviews $Users $Collection $profiles $interviews
    $fixtures = $interviews
}
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare test fixtures.' }

& $JMeter -n -t (Join-Path $PSScriptRoot "$Scenario.jmx") "-Jusers=$Users" "-Jfixtures=$fixtures" `
    "-JscriptsDir=$PSScriptRoot" -l $result -j (Join-Path $OutputDirectory "$name.log") -e -o $html
if ($LASTEXITCODE -ne 0) { throw 'JMeter ended with an execution error.' }

& node (Join-Path $PSScriptRoot 'summarize.mjs') (Join-Path $OutputDirectory "$name-summary.json") $result
if ($LASTEXITCODE -ne 0) { throw 'Could not summarize JMeter results.' }
