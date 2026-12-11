# Host-side Django test runner.
# Loads repo-root .env, points at Compose-published Postgres, then runs pytest.
#
# Usage (from anywhere):
#   .\scripts\run-backend-tests.ps1
#   .\scripts\run-backend-tests.ps1 core/tests/test_database_foundation.py -v
#
# Always runs with --cov (fail_under / show_missing come from pyproject.toml).
#
# Compose publishes Postgres at 127.0.0.1:5433. Inside the django container the
# host is "postgres" and the port is 5432 — this script is for host runs only.

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendApp = Join-Path $RepoRoot "backend\app"
$EnvFile = Join-Path $RepoRoot ".env"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $EnvFile)) {
    throw "Missing $EnvFile — copy .env.example to .env and set secrets first."
}
if (-not (Test-Path $VenvPython)) {
    throw "Missing $VenvPython — create the project venv at the repo root first."
}
if (-not (Test-Path $BackendApp)) {
    throw "Missing backend app directory: $BackendApp"
}

Get-Content $EnvFile | ForEach-Object {
    if ($_ -match '^\s*#' -or $_ -match '^\s*$') { return }
    if ($_ -match '^\s*([^=]+)=(.*)$') {
        $name = $Matches[1].Trim()
        # Quoted values keep their content; unquoted values drop a trailing
        # " # comment" so it never becomes part of the setting.
        $raw = $Matches[2].Trim()
        if ($raw -match '^(["''])(.*?)\1') {
            $value = $Matches[2]
        } else {
            $value = ($raw -replace '\s+#.*$', '').Trim()
        }
        Set-Item -Path "Env:$name" -Value $value
    }
}

# Host-side overrides for docker-compose.yml port publish (127.0.0.1:5433->5432).
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "5433"
$env:DJANGO_SETTINGS_MODULE = "app_settings.settings.test"

if (-not $env:POSTGRES_PASSWORD) {
    throw "POSTGRES_PASSWORD is empty after loading .env — set it in the repo-root .env file."
}

Write-Host "Running pytest --cov against $($env:POSTGRES_HOST):$($env:POSTGRES_PORT) (settings=$($env:DJANGO_SETTINGS_MODULE))"
Set-Location $BackendApp
# --cov alone would swallow the next CLI arg as the coverage source. Pin packages
# so remaining args stay test paths / pytest options. fail_under lives in pyproject.toml.
& $VenvPython -m pytest --cov=core --cov=app_settings --cov=conversations --cov=support @PytestArgs
exit $LASTEXITCODE
