# Host-side FastAPI AI service test runner.
# Uses the ai/ virtualenv and runs pytest with coverage. fail_under lives in ai/pyproject.toml.
#
# Usage (from anywhere):
#   .\scripts\run-ai-tests.ps1
#   .\scripts\run-ai-tests.ps1 tests/unit -v
#
# The AI service has no database, so no Compose services are needed for these tests.

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$AiApp = Join-Path $RepoRoot "ai"
$VenvPython = Join-Path $AiApp ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Missing $VenvPython - create the ai virtualenv first (ai/.venv)."
}
if (-not (Test-Path $AiApp)) {
    throw "Missing AI service directory: $AiApp"
}

Write-Host "Running pytest --cov in $AiApp"
Set-Location $AiApp
# --cov=src matches the package under test. Pinning it keeps remaining args as test paths or pytest options.
& $VenvPython -m pytest --cov=src @PytestArgs
exit $LASTEXITCODE
