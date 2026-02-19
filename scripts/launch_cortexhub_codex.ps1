param(
    [string]$ApiUrl = "",
    [string]$ApiKey = "",
    [string]$ProjectId = "",
    [string]$AgentId = "",
    [string]$CodexPath = "",
    [switch]$NoSearch,
    [switch]$NoPriorityPrompt,
    [switch]$SkipBuild,
    [switch]$SkipDocker,
    [switch]$NoUi
)

$ErrorActionPreference = "Stop"

if (-not $ApiUrl) { $ApiUrl = $env:CORTEXHUB_API_URL }
if (-not $ApiUrl) { $ApiUrl = "http://localhost:8000" }
if (-not $ApiKey) { $ApiKey = $env:CORTEXHUB_API_KEY }
if (-not $ProjectId) { $ProjectId = $env:CORTEXHUB_PROJECT_ID }
if (-not $AgentId) { $AgentId = $env:CORTEXHUB_AGENT_ID }

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Assert-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' is not available in PATH."
    }
}

function Resolve-CodexExe([string]$PreferredPath) {
    if ($PreferredPath) {
        if (Test-Path $PreferredPath) {
            return (Resolve-Path $PreferredPath).Path
        }
        throw "Provided -CodexPath does not exist: $PreferredPath"
    }

    $cmd = Get-Command codex -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $cmdExe = Get-Command codex.exe -ErrorAction SilentlyContinue
    if ($cmdExe) { return $cmdExe.Source }

    $vsExtRoot = Join-Path $env:USERPROFILE ".vscode\extensions"
    if (Test-Path $vsExtRoot) {
        $matches = Get-ChildItem -Path $vsExtRoot -Recurse -Filter "codex.exe" -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -like "*openai.chatgpt*" } |
            Sort-Object LastWriteTime -Descending
        if ($matches -and $matches.Count -gt 0) {
            return $matches[0].FullName
        }
    }

    return $null
}

function Wait-ApiReady([string]$BaseUrl, [int]$MaxAttempts = 90, [int]$DelaySeconds = 2) {
    $readyUrl = "$BaseUrl/v1/ready"
    for ($i = 1; $i -le $MaxAttempts; $i++) {
        try {
            $resp = Invoke-RestMethod -Uri $readyUrl -Method Get -TimeoutSec 4
            if ($resp.status -eq "ready") {
                Write-Host "API ready at $readyUrl"
                return
            }
        } catch {
            # API may still be starting.
        }

        if ($i -eq $MaxAttempts) {
            throw "CortexHub API did not become ready at $readyUrl in time."
        }
        Start-Sleep -Seconds $DelaySeconds
    }
}

function Test-McpServer(
    [string]$ScriptPath,
    [string]$ApiUrl,
    [string]$ApiKey,
    [string]$ProjectId,
    [string]$AgentId
) {
    $probeInput = @(
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"launcher","version":"0.1.2"}}}',
        '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
    ) -join "`n"

    $oldApiUrl = $env:CORTEXHUB_API_URL
    $oldApiKey = $env:CORTEXHUB_API_KEY
    $oldProjectId = $env:CORTEXHUB_PROJECT_ID
    $oldAgentId = $env:CORTEXHUB_AGENT_ID

    try {
        $env:CORTEXHUB_API_URL = $ApiUrl
        $env:CORTEXHUB_API_KEY = $ApiKey
        $env:CORTEXHUB_PROJECT_ID = $ProjectId
        $env:CORTEXHUB_AGENT_ID = $AgentId

        $rawOutput = $probeInput | python $ScriptPath --transport stdio 2>$null
    } finally {
        $env:CORTEXHUB_API_URL = $oldApiUrl
        $env:CORTEXHUB_API_KEY = $oldApiKey
        $env:CORTEXHUB_PROJECT_ID = $oldProjectId
        $env:CORTEXHUB_AGENT_ID = $oldAgentId
    }

    $responses = @()
    foreach ($line in $rawOutput) {
        if ($line -is [string] -and $line.TrimStart().StartsWith("{")) {
            try {
                $responses += ($line | ConvertFrom-Json)
            } catch {
                # Ignore non-JSON noise.
            }
        }
    }

    $initResp = $responses | Where-Object { $_.id -eq 1 } | Select-Object -First 1
    $toolsResp = $responses | Where-Object { $_.id -eq 2 } | Select-Object -First 1
    $toolCount = @($toolsResp.result.tools).Count

    if (-not $initResp -or -not $initResp.result.serverInfo) {
        throw "MCP initialize probe failed."
    }
    if ($toolCount -lt 1) {
        throw "MCP tools/list probe failed (no tools reported)."
    }

    Write-Host "MCP probe OK: server=$($initResp.result.serverInfo.name), version=$($initResp.result.serverInfo.version), tools=$toolCount"
}

function Configure-CodexMcp(
    [string]$CodexExe,
    [string]$McpScript,
    [string]$ApiUrl,
    [string]$ApiKey,
    [string]$ProjectId,
    [string]$AgentId
) {
    & $CodexExe mcp remove cortexhub *> $null

    $args = @(
        "mcp", "add", "cortexhub",
        "--env", "CORTEXHUB_API_URL=$ApiUrl",
        "--env", "CORTEXHUB_API_KEY=$ApiKey",
        "--env", "CORTEXHUB_PROJECT_ID=$ProjectId",
        "--env", "CORTEXHUB_AGENT_ID=$AgentId",
        "--", "python", $McpScript
    )
    & $CodexExe @args | Out-Host
}

if (-not $ApiKey) {
    throw "Missing API key. Pass -ApiKey or set CORTEXHUB_API_KEY."
}
if (-not $ProjectId) {
    throw "Missing project ID. Pass -ProjectId or set CORTEXHUB_PROJECT_ID."
}
if (-not $AgentId) {
    throw "Missing agent ID. Pass -AgentId or set CORTEXHUB_AGENT_ID."
}
if ($ApiKey -like "<*>" -or $ProjectId -like "<*>" -or $AgentId -like "<*>") {
    throw "Placeholder values detected. Replace <YOUR_...> values with real credentials."
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$McpScript = Join-Path $RepoRoot "cortexhub_mcp_server.py"

if (-not (Test-Path $McpScript)) {
    throw "MCP server script not found at $McpScript"
}

Assert-Command "docker"
Assert-Command "python"
$CodexExe = Resolve-CodexExe -PreferredPath $CodexPath
if (-not $CodexExe) {
    throw "Codex executable not found. Add it to PATH or pass -CodexPath 'C:\path\to\codex.exe'."
}
Write-Host "Using Codex executable: $CodexExe"

if ($SkipDocker) {
    Write-Step "Skipping Docker startup"
} else {
    Write-Step "Starting CortexHub services"
    if ($SkipBuild) {
        docker compose up -d | Out-Host
    } else {
        docker compose up -d --build | Out-Host
    }
}

Write-Step "Waiting for API readiness"
Wait-ApiReady -BaseUrl $ApiUrl

Write-Step "Probing CortexHub MCP server"
Test-McpServer -ScriptPath $McpScript -ApiUrl $ApiUrl -ApiKey $ApiKey -ProjectId $ProjectId -AgentId $AgentId

Write-Step "Registering CortexHub MCP server in Codex"
Configure-CodexMcp -CodexExe $CodexExe -McpScript $McpScript -ApiUrl $ApiUrl -ApiKey $ApiKey -ProjectId $ProjectId -AgentId $AgentId
& $CodexExe mcp list | Out-Host

if ($NoUi) {
    Write-Host ""
    Write-Host "Done. CortexHub is ready and Codex MCP is configured. UI launch was skipped (-NoUi)." -ForegroundColor Green
    return
}

Write-Step "Opening VS Code"
if (Get-Command code -ErrorAction SilentlyContinue) {
    Start-Process code -ArgumentList "." -WorkingDirectory $RepoRoot | Out-Null
} elseif (Get-Command devenv -ErrorAction SilentlyContinue) {
    Start-Process devenv -ArgumentList $RepoRoot | Out-Null
} else {
    Write-Warning "Neither 'code' nor 'devenv' was found. Open your IDE manually."
}

Write-Step "Launching Codex in a new PowerShell window"
$escapedRoot = $RepoRoot.Replace("'", "''")
$escapedApiUrl = $ApiUrl.Replace("'", "''")
$escapedApiKey = $ApiKey.Replace("'", "''")
$escapedProjectId = $ProjectId.Replace("'", "''")
$escapedAgentId = $AgentId.Replace("'", "''")
$escapedCodexExe = $CodexExe.Replace("'", "''")
$codexDir = Split-Path -Parent $CodexExe
$escapedCodexDir = $codexDir.Replace("'", "''")
$priorityPromptPath = Join-Path $RepoRoot "docs\codex_cortexhub_priority_prompt.md"
$escapedPriorityPromptPath = $priorityPromptPath.Replace("'", "''")
$searchFlag = if ($NoSearch) { "0" } else { "1" }
$priorityPromptFlag = if ($NoPriorityPrompt) { "0" } else { "1" }

$launchCommand = @"
Set-Location -LiteralPath '$escapedRoot'
`$env:CORTEXHUB_API_URL = '$escapedApiUrl'
`$env:CORTEXHUB_API_KEY = '$escapedApiKey'
`$env:CORTEXHUB_PROJECT_ID = '$escapedProjectId'
`$env:CORTEXHUB_AGENT_ID = '$escapedAgentId'
`$env:PATH = '$escapedCodexDir;' + `$env:PATH
Write-Host 'CortexHub MCP is configured as server: cortexhub' -ForegroundColor Green
Write-Host 'If needed, run: codex mcp list'
`$launchArgs = @()
if ('$searchFlag' -eq '1') { `$launchArgs += '--search' }
if (('$priorityPromptFlag' -eq '1') -and (Test-Path '$escapedPriorityPromptPath')) {
    `$bootstrapPrompt = (Get-Content -Raw '$escapedPriorityPromptPath').Trim()
    if (`$bootstrapPrompt) { `$launchArgs += `$bootstrapPrompt }
}
& '$escapedCodexExe' @launchArgs
"@

Start-Process powershell -ArgumentList @("-NoExit", "-Command", $launchCommand) -WorkingDirectory $RepoRoot | Out-Null

Write-Host ""
Write-Host "Done. VS Code should be open and Codex should now be running with CortexHub MCP configured." -ForegroundColor Green
