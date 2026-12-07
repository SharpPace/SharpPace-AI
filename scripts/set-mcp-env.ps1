# scripts/set-mcp-env.ps1
# Stores MCP tokens as user-level environment variables (persist across restarts).
$names = @('AMOS_REMOTE_TOKEN', 'TFE_TOKEN', 'GITHUB_PERSONAL_ACCESS_TOKEN')

foreach ($name in $names) {
    $secure = Read-Host -Prompt "Value for $name (input hidden, Enter to skip)" -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
    if ([string]::IsNullOrEmpty($value)) { Write-Host "Skipped $name"; continue }
    [Environment]::SetEnvironmentVariable($name, $value, 'User')
    Write-Host "Saved $name"
}
Write-Host "Done. Restart Claude Code (and any terminal) so it picks up the new values."
