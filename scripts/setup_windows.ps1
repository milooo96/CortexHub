param(
    [switch]$BootstrapDemo = $true
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Command-Exists {
    param([string]$Name)
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Wait-ForDocker {
    param(
        [int]$Attempts = 180,
        [int]$DelaySeconds = 2
    )

    for ($i = 0; $i -lt $Attempts; $i++) {
        try {
            & docker info *> $null
            if ($LASTEXITCODE -eq 0) {
                return $true
            }
        } catch {
            # Ignore until timeout.
        }
        Start-Sleep -Seconds $DelaySeconds
    }
    return $false
}

function Wait-ForApiReady {
    param(
        [string]$Url = "http://localhost:8000/v1/ready",
        [int]$Attempts = 180,
        [int]$DelaySeconds = 2
    )

    for ($i = 0; $i -lt $Attempts; $i++) {
        try {
            $res = Invoke-RestMethod -Method GET -Uri $Url
            if ($null -ne $res -and $res.status -eq "ready") {
                return $true
            }
        } catch {
            # Keep waiting.
        }
        Start-Sleep -Seconds $DelaySeconds
    }
    return $false
}

$scriptsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Resolve-Path (Join-Path $scriptsDir "..")
Set-Location $projectRoot

Write-Step "Project root: $projectRoot"

if (-not (Test-Path ".env")) {
    if (-not (Test-Path ".env.example")) {
        throw "Missing .env.example in project root."
    }
    Write-Step "Creating .env from .env.example"
    Copy-Item ".env.example" ".env"
}

if (-not (Command-Exists "docker")) {
    Write-Step "Docker CLI not found. Installing Docker Desktop with winget"
    if (-not (Command-Exists "winget")) {
        throw "winget is not available. Install Docker Desktop manually, then rerun this script."
    }

    & winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements

    $dockerBin = "C:\Program Files\Docker\Docker\resources\bin"
    if (Test-Path $dockerBin) {
        $env:Path = "$env:Path;$dockerBin"
    }
}

if (-not (Command-Exists "docker")) {
    throw "Docker CLI still not found in PATH. Open a new PowerShell window and rerun this script."
}

if (-not (Get-Process -Name "Docker Desktop" -ErrorAction SilentlyContinue)) {
    $desktopExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $desktopExe) {
        Write-Step "Starting Docker Desktop"
        Start-Process $desktopExe
    }
}

Write-Step "Waiting for Docker engine"
if (-not (Wait-ForDocker)) {
    throw "Docker engine did not become ready. Open Docker Desktop, wait until it says Running, then rerun."
}

Write-Step "Starting CortexHub containers"
& docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
    Write-Step "Docker compose failed. Collecting service logs"
    & docker compose logs api worker beat qdrant --tail 150
    throw "docker compose up failed; aborting readiness wait."
}

Write-Step "Waiting for API readiness"
if (-not (Wait-ForApiReady)) {
    & docker compose logs api worker beat qdrant --tail 150
    throw "API did not become ready in time."
}

if ($BootstrapDemo) {
    Write-Step "Bootstrapping demo API key / project / agent"

    $keyResp = Invoke-RestMethod `
        -Method POST `
        -Uri "http://localhost:8000/v1/auth/keys" `
        -ContentType "application/json" `
        -Body '{"name":"local-dev-key","namespace_id":"dev-namespace","scopes":["read","write"]}'

    $apiKey = $keyResp.key
    $headers = @{ Authorization = "Bearer $apiKey" }
    $projectName = "demo-project"
    $agentName = "demo-agent"

    $projectsPage = Invoke-RestMethod `
        -Method GET `
        -Uri "http://localhost:8000/v1/projects?limit=200" `
        -Headers $headers
    $project = $projectsPage.items | Where-Object { $_.name -eq $projectName } | Select-Object -First 1

    if ($null -eq $project) {
        $project = Invoke-RestMethod `
            -Method POST `
            -Uri "http://localhost:8000/v1/projects" `
            -Headers $headers `
            -ContentType "application/json" `
            -Body "{""name"":""$projectName"",""domain"":""general"",""conflict_strategy"":""LATEST_WINS""}"
    } else {
        Write-Host "Reusing existing project: $($project.id)"
    }

    $agentsPage = Invoke-RestMethod `
        -Method GET `
        -Uri "http://localhost:8000/v1/agents?project_id=$($project.id)&limit=200" `
        -Headers $headers
    $agent = $agentsPage.items | Where-Object { $_.name -eq $agentName } | Select-Object -First 1

    if ($null -eq $agent) {
        $agent = Invoke-RestMethod `
            -Method POST `
            -Uri "http://localhost:8000/v1/agents" `
            -Headers $headers `
            -ContentType "application/json" `
            -Body "{""name"":""$agentName"",""project_id"":""$($project.id)"",""framework"":""custom""}"
    } else {
        Write-Host "Reusing existing agent: $($agent.id)"
    }

    Write-Host ""
    Write-Host "CortexHub is ready." -ForegroundColor Green
    Write-Host "API: http://localhost:8000/docs"
    Write-Host "API key (save this): $apiKey"
    Write-Host "Project ID: $($project.id)"
    Write-Host "Agent ID: $($agent.id)"
    Write-Host ""
    Write-Host "Stop stack: docker compose down"
    exit 0
}

Write-Host ""
Write-Host "CortexHub is ready." -ForegroundColor Green
Write-Host "API: http://localhost:8000/docs"
Write-Host "Stop stack: docker compose down"
