# run_cortexhub_mcp.ps1
# Launcher script for the CortexHub MCP server on Windows.
#
# Usage:
#   .\run_cortexhub_mcp.ps1
#
# Configure the variables below or set them as system environment variables
# before running.

param(
    [string]$ApiUrl    = $env:CORTEXHUB_API_URL    ?? "http://localhost:8000",
    [string]$ApiKey    = $env:CORTEXHUB_API_KEY    ?? "",
    [string]$ProjectId = $env:CORTEXHUB_PROJECT_ID ?? "",
    [string]$AgentId   = $env:CORTEXHUB_AGENT_ID   ?? "codex"
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$McpScript = Join-Path $ScriptDir "cortexhub_mcp_server.py"

if (-not (Test-Path $McpScript)) {
    Write-Error "cortexhub_mcp_server.py not found at: $McpScript"
    exit 1
}

$env:CORTEXHUB_API_URL    = $ApiUrl
$env:CORTEXHUB_API_KEY    = $ApiKey
$env:CORTEXHUB_PROJECT_ID = $ProjectId
$env:CORTEXHUB_AGENT_ID   = $AgentId

Write-Host "Starting CortexHub MCP server..."
Write-Host "  API URL   : $ApiUrl"
Write-Host "  Project   : $ProjectId"
Write-Host "  Agent     : $AgentId"
Write-Host ""

python $McpScript --transport stdio
