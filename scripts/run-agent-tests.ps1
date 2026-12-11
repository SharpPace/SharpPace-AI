# Host-side test runner for the agent services and the shared contracts package.
# Uses the Python virtualenv of the support agent (agents/customer-support-agent/.venv)
# and runs pytest with coverage per project. fail_under lives in each pyproject.toml.
#
# Usage (from anywhere):
#   .\scripts\run-agent-tests.ps1                                  # all projects
#   .\scripts\run-agent-tests.ps1 -Project platform-planner        # one project
#   .\scripts\run-agent-tests.ps1 -Project customer-support-agent tests/unit -v
#
# Projects: agent-contracts, platform-planner, customer-support-agent.
# None of them needs Compose for the unit tests.

[CmdletBinding()]
param(
    [ValidateSet("all", "agent-contracts", "platform-planner", "customer-support-agent")]
    [string]$Project = "all",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$Projects = [ordered]@{
    "agent-contracts"        = @{ Path = "packages/agent-contracts"; Cov = "agent_contracts"; Extra = @("-o", "pythonpath=src") }
    "platform-planner"       = @{ Path = "agents/platform-planner"; Cov = "src"; Extra = @() }
    "customer-support-agent" = @{ Path = "agents/customer-support-agent"; Cov = "src"; Extra = @() }
}

$VenvPython = Join-Path $RepoRoot "agents/customer-support-agent/.venv/Scripts/python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Missing $VenvPython - create the virtualenv first (agents/customer-support-agent/.venv)."
}

$names = if ($Project -eq "all") { $Projects.Keys } else { @($Project) }
$failed = @()
foreach ($name in $names) {
    $spec = $Projects[$name]
    $dir = Join-Path $RepoRoot $spec.Path
    Write-Host "== $name ($dir)"
    Push-Location $dir
    try {
        & $VenvPython -m pytest @($spec.Extra) "--cov=$($spec.Cov)" @PytestArgs
        if ($LASTEXITCODE -ne 0) { $failed += $name }
    }
    finally {
        Pop-Location
    }
}

if ($failed.Count -gt 0) {
    Write-Host "FAILED: $($failed -join ', ')"
    exit 1
}
exit 0
