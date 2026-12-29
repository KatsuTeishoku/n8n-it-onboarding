<#
.SYNOPSIS
    Bootstraps Project 16 (n8n Employee IT Onboarding) on Windows 10/11 or Linux PowerShell 7.
#>
[CmdletBinding()]
param(
    [ValidateSet("standalone", "attach")]
    [string]$Mode = "standalone"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-RandomHex {
    param([int]$ByteCount)
    $bytes = New-Object byte[] $ByteCount
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return ([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant()
}

$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    Write-Output "[bootstrap.ps1] Project 16: n8n Employee IT Onboarding (Mode=$Mode)"

    $envPath = Join-Path $projectRoot ".env"
    if (-not (Test-Path $envPath)) {
        Write-Output "[bootstrap.ps1] Generating .env with cryptographically random secrets..."
        $envLines = @(
            "PROJECT_VERSION=1.0.0",
            "TZ=Asia/Manila",
            "CONNECTOR_MODE=mock",
            "DEFAULT_IDP_PROVIDER=google_workspace",
            "GOOGLE_WORKSPACE_DOMAIN=company.local",
            "ENTRA_TENANT_ID=",
            "ENTRA_CLIENT_ID=",
            "ENTRA_CLIENT_SECRET=",
            "SLACK_SCIM_TOKEN=",
            "GITHUB_ORG=company-eng",
            "GITHUB_TOKEN=",
            "JIRA_BASE_URL=",
            "JIRA_API_EMAIL=",
            "JIRA_API_TOKEN=",
            "META_PG_DB=onboard_meta",
            "META_PG_USER=onboard_admin",
            "META_PG_PASSWORD=$(Get-RandomHex 20)",
            "HUB_HOST_PORT=8106",
            "ONBOARD_API_TOKEN=$(Get-RandomHex 24)",
            "ONBOARD_HMAC_SECRET=$(Get-RandomHex 32)",
            "LAPTOP_SLA_HOURS=48",
            "GRAFANA_HOST_PORT=3008",
            "GRAFANA_ADMIN_USER=admin",
            "GRAFANA_ADMIN_PASSWORD=$(Get-RandomHex 16)",
            "N8N_HOST_PORT=5686",
            "N8N_ENCRYPTION_KEY=$(Get-RandomHex 24)",
            "N8N_OWNER_EMAIL=admin@onboard.local",
            "N8N_OWNER_PASSWORD=Onb!$(Get-RandomHex 10)",
            "N8N_WEBHOOK_BASE=http://127.0.0.1:5686",
            "N8N_CONTAINER=onboard-n8n"
        )
        [System.IO.File]::WriteAllLines($envPath, $envLines, [System.Text.UTF8Encoding]::new($false))
    }

    $envMap = @{}
    foreach ($line in (Get-Content -Path $envPath)) {
        if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
        $parts = $line.Split('=', 2)
        $envMap[$parts[0].Trim()] = $parts[1].Trim()
    }

    if ($Mode -eq "standalone") {
        & docker compose --profile standalone up -d --build
    } else {
        & docker compose up -d --build
        & docker network connect onboard_net n8n 2>$null
    }

    $hubPort = $envMap["HUB_HOST_PORT"]
    $grafPort = $envMap["GRAFANA_HOST_PORT"]
    $n8nPort = $envMap["N8N_HOST_PORT"]
    $n8nContainer = $envMap["N8N_CONTAINER"]

    Write-Output "[bootstrap.ps1] Waiting for hub and Grafana health..."
    for ($i = 0; $i -lt 45; $i++) {
        try {
            $h1 = Invoke-RestMethod -Uri "http://127.0.0.1:$hubPort/health" -TimeoutSec 3
            $h2 = Invoke-RestMethod -Uri "http://127.0.0.1:$grafPort/api/health" -TimeoutSec 3
            if ($h1.status -eq "ok" -and $h2.database -eq "ok") { break }
        } catch {
            Start-Sleep -Seconds 2
        }
    }

    if ($Mode -eq "standalone") {
        for ($i = 0; $i -lt 45; $i++) {
            try {
                $null = Invoke-RestMethod -Uri "http://127.0.0.1:$n8nPort/healthz/readiness" -TimeoutSec 3
                break
            } catch {
                Start-Sleep -Seconds 2
            }
        }
        try {
            $setupBody = @{
                email     = $envMap["N8N_OWNER_EMAIL"]
                firstName = "Jhaycee"
                lastName  = "Acain"
                password  = $envMap["N8N_OWNER_PASSWORD"]
            } | ConvertTo-Json
            $null = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$n8nPort/rest/owner/setup" -ContentType "application/json" -Body $setupBody -TimeoutSec 5
        } catch {
            Write-Verbose "n8n owner already initialized."
        }

        foreach ($wf in @("/workflows/01-employee-it-onboarding.json", "/workflows/02-retry-and-laptop-tracker.json", "/workflows/03-onboarding-sla-watchdog.json")) {
            & docker exec $n8nContainer n8n import:workflow --input=$wf | Out-Null
        }
        foreach ($wid in @("onboard-wf-01", "onboard-wf-02", "onboard-wf-03")) {
            & docker exec $n8nContainer n8n publish:workflow --id=$wid 2>$null | Out-Null
        }
        & docker restart $n8nContainer | Out-Null
    }

    Write-Output "[bootstrap.ps1] Stack ready!"
    Write-Output "  Control UI : http://127.0.0.1:$hubPort/"
    Write-Output "  Grafana    : http://127.0.0.1:$grafPort/d/onboard-overview"
    if ($Mode -eq "standalone") {
        Write-Output "  n8n        : http://127.0.0.1:$n8nPort/"
    }
} finally {
    Pop-Location
}
