<#
.SYNOPSIS
    Runs 9 cross-platform PowerShell 7 verification checks for Project 16 (n8n Employee IT Onboarding).
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot ".env"
if (-not (Test-Path $envPath)) {
    throw ".env file not found. Run scripts/bootstrap.ps1 first."
}

$envMap = @{}
foreach ($line in (Get-Content -Path $envPath)) {
    if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
    $parts = $line.Split('=', 2)
    $envMap[$parts[0].Trim()] = $parts[1].Trim()
}

$hub = "http://127.0.0.1:$($envMap['HUB_HOST_PORT'])"
$graf = "http://127.0.0.1:$($envMap['GRAFANA_HOST_PORT'])"
$n8n = $envMap["N8N_WEBHOOK_BASE"]
$tok = $envMap["ONBOARD_API_TOKEN"]
$headers = @{ "X-Onboard-Token" = $tok }

$passed = 0
$failed = 0

function Invoke-Check {
    param([string]$Label, [scriptblock]$Test)
    try {
        $ok = & $Test
        if ($ok) {
            Write-Output "  [PASS] $Label"
            $script:passed++
        } else {
            Write-Output "  [FAIL] $Label"
            $script:failed++
        }
    } catch {
        Write-Output "  [FAIL] $Label ($($_.Exception.Message))"
        $script:failed++
    }
}

Write-Output "[verify.ps1] Running 9 PowerShell 7 checks for Project 16..."

Invoke-Check "01. Hub /health reports ok and postgres connected" {
    $r = Invoke-RestMethod -Uri "$hub/health" -TimeoutSec 5
    return ($r.status -eq "ok" -and $r.postgres -eq "connected")
}

Invoke-Check "02. Control UI returns Enterprise Provisioning HTML" {
    $r = Invoke-WebRequest -Uri "$hub/" -TimeoutSec 5
    return ($r.StatusCode -eq 200 -and $r.Content -match "Enterprise Provisioning Control UI")
}

Invoke-Check "03. Grafana onboard-overview dashboard is provisioned" {
    $pair = "$($envMap['GRAFANA_ADMIN_USER']):$($envMap['GRAFANA_ADMIN_PASSWORD'])"
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($pair))
    $r = Invoke-RestMethod -Uri "$graf/api/dashboards/uid/onboard-overview" -Headers @{ Authorization = "Basic $b64" } -TimeoutSec 5
    return ($r.dashboard.uid -eq "onboard-overview")
}

Invoke-Check "04. Hub rejects unauthenticated /api/profiles with 401" {
    $resp = Invoke-WebRequest -Uri "$hub/api/profiles" -SkipHttpErrorCheck -TimeoutSec 5
    return ($resp.StatusCode -eq 401)
}

Invoke-Check "05. Hub returns 5 RBAC role profiles with valid token" {
    $r = Invoke-RestMethod -Uri "$hub/api/profiles" -Headers $headers -TimeoutSec 5
    return (($r.roles.PSObject.Properties | Measure-Object).Count -eq 5)
}

Invoke-Check "06. WF-01 provisions 5 systems via PowerShell 7 webhook call" {
    $body = @{
        employee_id   = "EMP-PS7-001"
        full_name     = "Carla Mendoza"
        email         = "carla.mendoza@company.local"
        role          = "finance"
        idp_provider  = "entra_id"
        manager_email = "cfo@company.local"
        start_date    = "2026-12-22"
    } | ConvertTo-Json
    $r = Invoke-RestMethod -Method Post -Uri "$n8n/webhook/onboard-hire" -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 15
    return ($r.status -eq "completed" -and $r.provisioned_count -eq 5)
}

Invoke-Check "07. WF-01 idempotent replay returns idempotent_replay=true" {
    $body = @{
        employee_id  = "EMP-PS7-001"
        full_name    = "Carla Mendoza"
        email        = "carla.mendoza@company.local"
        role         = "finance"
        idp_provider = "entra_id"
    } | ConvertTo-Json
    $r = Invoke-RestMethod -Method Post -Uri "$n8n/webhook/onboard-hire" -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 15
    return ($r.idempotent_replay -eq $true -and $r.provisioned_count -eq 5)
}

Invoke-Check "08. WF-02 advances laptop task status to imaging" {
    $body = @{
        action      = "laptop_status"
        employee_id = "EMP-PS7-001"
        status      = "imaging"
    } | ConvertTo-Json
    $r = Invoke-RestMethod -Method Post -Uri "$n8n/webhook/onboard-retry" -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 15
    return ($r.status -eq "imaging")
}

Invoke-Check "09. WF-03 Watchdog returns healthy status with Postgres ok" {
    $r = Invoke-RestMethod -Method Post -Uri "$n8n/webhook/onboard-watchdog" -Headers $headers -TimeoutSec 15
    return ($r.hub_health_code -eq 200 -and $r.pg_ok -eq $true)
}

Write-Output "------------------------------------------------------------"
Write-Output "verify.ps1 summary: PASS=$passed FAIL=$failed (total=$($passed + $failed))"
if ($failed -gt 0) { exit 1 }
