<#
.SYNOPSIS
    MediVora AI Local Release & Demo Lifecycle CLI (v1.7.0-local.1)
.DESCRIPTION
    Manages the local Docker Compose deployment using existing pre-built 1.7.0-dev images
    with isolated project name `medivora-local` and strict 127.0.0.1 loopback bindings.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("init-env", "start", "stop", "status", "logs", "seed", "backup", "restore", "reset-demo")]
    [string]$Action,

    [ValidateSet("standard", "ai", "enterprise")]
    [string]$Mode = "standard",

    [string]$Service = "",
    [string]$BackupFile = "",
    [switch]$Force,
    [switch]$Confirm,
    [switch]$Follow
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$EnvExample = Join-Path $RepoRoot ".env.local-demo.example"
$EnvFile = Join-Path $RepoRoot ".env.local-demo"
$CredsFile = Join-Path $RepoRoot ".local-demo-credentials.txt"
$ComposeProd = Join-Path $RepoRoot "docker-compose.prod.yml"
$ComposeLocal = Join-Path $RepoRoot "docker-compose.local.yml"
$BackupDir = Join-Path $RepoRoot "infrastructure\backups"
$ProjectName = "medivora-local"

function New-RandomHex([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant()
}

function New-RandomBase64([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes)
}

function New-RandomAlphaNum([int]$Length) {
    $chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#%"
    $bytes = New-Object byte[] $Length
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $sb = New-Object System.Text.StringBuilder
    for ($i = 0; $i -lt $Length; $i++) {
        [void]$sb.Append($chars[$bytes[$i] % $chars.Length])
    }
    return $sb.ToString()
}

function Read-EnvMap([string]$Path) {
    $map = @{}
    if (-not (Test-Path $Path)) { return $map }
    foreach ($line in Get-Content $Path) {
        $trim = $line.Trim()
        if (-not $trim -or $trim.StartsWith("#")) { continue }
        $idx = $trim.IndexOf("=")
        if ($idx -le 0) { continue }
        $k = $trim.Substring(0, $idx).Trim()
        $v = $trim.Substring($idx + 1).Trim()
        if ($v.StartsWith('"') -and $v.EndsWith('"') -and $v.Length -ge 2) {
            $v = $v.Substring(1, $v.Length - 2)
        }
        $map[$k] = $v
    }
    return $map
}

function Assert-EnvReady {
    if (-not (Test-Path $EnvFile)) {
        throw "Missing $EnvFile. Run '.\infrastructure\scripts\medivora-local.ps1 -Action init-env' first."
    }
}

function Invoke-Compose([string[]]$ComposeArgs, [string[]]$Profiles = @()) {
    $baseArgs = @("compose", "-p", $ProjectName, "--env-file", $EnvFile, "-f", $ComposeProd, "-f", $ComposeLocal)
    foreach ($prof in $Profiles) {
        $baseArgs += @("--profile", $prof)
    }
    $allArgs = $baseArgs + $ComposeArgs
    & docker @allArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker $($allArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Wait-ForHealth([string[]]$RequiredServices, [int]$TimeoutSeconds = 180) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    Write-Host "[WAIT] Waiting for services to become healthy: $($RequiredServices -join ', ') ..."
    while ((Get-Date) -lt $deadline) {
        $raw = & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal ps --format json 2>$null
        $states = @{}
        if ($raw) {
            foreach ($line in ($raw -split "`r?`n")) {
                if (-not $line.Trim()) { continue }
                try {
                    $obj = $line | ConvertFrom-Json
                    $states[$obj.Service] = @{
                        State  = $obj.State
                        Health = $obj.Health
                    }
                } catch {}
            }
        }
        $allReady = $true
        foreach ($svc in $RequiredServices) {
            if (-not $states.ContainsKey($svc)) { $allReady = $false; break }
            $st = $states[$svc]
            if ($st.State -ne "running") { $allReady = $false; break }
            if ($st.Health -and $st.Health -ne "healthy") { $allReady = $false; break }
        }
        if ($allReady) {
            Write-Host "[OK] All required services are running and healthy."
            return
        }
        Start-Sleep -Seconds 3
    }
    & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal ps
    throw "Timed out after ${TimeoutSeconds}s waiting for healthy services: $($RequiredServices -join ', ')"
}

switch ($Action) {
    "init-env" {
        if (-not (Test-Path $EnvExample)) {
            throw "Template not found: $EnvExample"
        }
        if ((Test-Path $EnvFile) -and (-not $Force)) {
            Write-Host "[SKIP] $EnvFile already exists. Pass -Force to regenerate."
            return
        }
        $demoPass = "MvLocal!" + (New-RandomAlphaNum 16)
        $grafanaPass = New-RandomAlphaNum 20
        $content = Get-Content $EnvExample -Raw
        # Replace tokens individually so each gets a distinct CSPRNG value
        while ($content.Contains("__GENERATE_HEX_64__")) {
            $idx = $content.IndexOf("__GENERATE_HEX_64__")
            $content = $content.Remove($idx, "__GENERATE_HEX_64__".Length).Insert($idx, (New-RandomHex 32))
        }
        while ($content.Contains("__GENERATE_HEX_32__")) {
            $idx = $content.IndexOf("__GENERATE_HEX_32__")
            $content = $content.Remove($idx, "__GENERATE_HEX_32__".Length).Insert($idx, (New-RandomHex 16))
        }
        while ($content.Contains("__GENERATE_PASS__")) {
            $idx = $content.IndexOf("__GENERATE_PASS__")
            $val = New-RandomHex 16
            # Preserve known Grafana password for credentials file
            $before = $content.Substring([Math]::Max(0, $idx - 30), [Math]::Min(30, $idx))
            if ($before -match "GRAFANA_ADMIN_PASSWORD") { $val = $grafanaPass }
            $content = $content.Remove($idx, "__GENERATE_PASS__".Length).Insert($idx, $val)
        }
        while ($content.Contains("__GENERATE_B64_32__")) {
            $idx = $content.IndexOf("__GENERATE_B64_32__")
            $content = $content.Remove($idx, "__GENERATE_B64_32__".Length).Insert($idx, (New-RandomBase64 32))
        }
        $content = $content.Replace("__GENERATE_DEMO_PASS__", $demoPass)
        [System.IO.File]::WriteAllText($EnvFile, $content, (New-Object System.Text.UTF8Encoding $false))

        $credsText = @"
MediVora AI Local Demo Credentials (v1.7.0-local.1 — GITIGNORED, LOCAL USE ONLY)
Generated: $(Get-Date -Format "yyyy-MM-ddTHH:mm:ssK")
Scope: SYNTHETIC_WORKFLOW_VALIDATION_ONLY / ABDM_MODE=SYNTHETIC_READINESS_ONLY

Web UI URL      : http://127.0.0.1:8080
Grafana URL     : http://127.0.0.1:3001 (Enterprise mode; user: admin / password: $grafanaPass)

Shared Demo Account Password (all seeded synthetic roles): $demoPass

Seeded Accounts:
  1. Platform Super Admin   : platform.admin@medivora.ai       (PLATFORM_SUPER_ADMIN)
  2. Aurora Hospital Admin  : admin.aurora@medivora.ai         (ADMIN)
  3. Aurora Doctor          : doctor.aurora@medivora.ai        (DOCTOR)
  4. Aurora Nurse           : nurse.aurora@medivora.ai         (NURSE)
  5. Aurora Patient         : patient.aurora@medivora.ai       (PATIENT — Rajesh Mehta)
  6. Aurora Caregiver       : caregiver.aurora@medivora.ai     (CAREGIVER — Meera Mehta)
  7. Aurora Quality Dir     : quality.aurora@medivora.ai       (QUALITY_DIRECTOR)
  8. Veritas Hospital Admin : admin.veritas@medivora.ai        (ADMIN — Tenant 2)
  9. Veritas Doctor         : doctor.veritas@medivora.ai       (DOCTOR — Tenant 2)
 10. Veritas Patient        : patient.veritas@medivora.ai      (PATIENT — Tenant 2)
"@
        Set-Content -Path $CredsFile -Value $credsText -Encoding UTF8
        Write-Host "[OK] Generated $EnvFile and $CredsFile with CSPRNG secrets."
    }

    "start" {
        Assert-EnvReady
        $profiles = @()
        $required = @("postgres", "redis", "backend", "worker", "frontend")
        $prevMlflow = $env:MLFLOW_ENABLED
        if ($Mode -eq "ai") {
            $profiles = @("mlops")
            $required += "mlflow"
            $env:MLFLOW_ENABLED = "true"
        } elseif ($Mode -eq "enterprise") {
            $profiles = @("mlops", "observability")
            $required += @("mlflow", "prometheus", "grafana")
            $env:MLFLOW_ENABLED = "true"
        } else {
            $env:MLFLOW_ENABLED = "false"
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            Write-Host "[START] Starting MediVora AI local stack in '$Mode' mode (no-build, 127.0.0.1 loopback)..."
            Invoke-Compose -ComposeArgs @("up", "-d", "--no-build") -Profiles $profiles
            Wait-ForHealth -RequiredServices $required -TimeoutSeconds 180
        } finally {
            if ($null -eq $prevMlflow) {
                Remove-Item Env:\MLFLOW_ENABLED -ErrorAction SilentlyContinue
            } else {
                $env:MLFLOW_ENABLED = $prevMlflow
            }
        }
        $sw.Stop()

        $envMap = Read-EnvMap $EnvFile
        $fPort = if ($envMap.ContainsKey("FRONTEND_PORT")) { $envMap["FRONTEND_PORT"] } else { "8080" }
        $gPort = if ($envMap.ContainsKey("GRAFANA_PORT")) { $envMap["GRAFANA_PORT"] } else { "3001" }

        Write-Host ""
        Write-Host ("=" * 65)
        Write-Host ("MediVora AI Local Stack READY ({0} mode, {1:N1}s)" -f $Mode, $sw.Elapsed.TotalSeconds)
        Write-Host ("  App / Nginx Proxy : http://127.0.0.1:{0}" -f $fPort)
        Write-Host ("  API Health Ready  : http://127.0.0.1:{0}/health/ready" -f $fPort)
        Write-Host ("  API Docs (Swagger): http://127.0.0.1:{0}/api/v1/fhir/metadata" -f $fPort)
        if ($Mode -eq "enterprise") {
            Write-Host ("  Grafana UI        : http://127.0.0.1:{0}" -f $gPort)
        }
        Write-Host ("  Credentials File  : {0}" -f $CredsFile)
        Write-Host ("=" * 65)
        $containerIds = & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal ps -q
        if ($containerIds) {
            & docker stats --no-stream @containerIds
        }
    }

    "stop" {
        Assert-EnvReady
        Write-Host "[STOP] Stopping MediVora local containers (preserving persistent volumes)..."
        Invoke-Compose -ComposeArgs @("down") -Profiles @("mlops", "observability", "synthetic-seed")
        Write-Host "[OK] Containers stopped. Persistent volumes remain intact."
    }

    "status" {
        Assert-EnvReady
        Invoke-Compose -ComposeArgs @("ps", "-a") -Profiles @("mlops", "observability")
        $containerIds = & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal --profile mlops --profile observability ps -q
        if ($containerIds) {
            Write-Host ""
            & docker stats --no-stream @containerIds
        }
    }

    "logs" {
        Assert-EnvReady
        $logArgs = @("logs", "--tail", "100")
        if ($Follow) { $logArgs += "-f" }
        if ($Service) { $logArgs += $Service }
        Invoke-Compose -ComposeArgs $logArgs -Profiles @("mlops", "observability")
    }

    "seed" {
        Assert-EnvReady
        Wait-ForHealth -RequiredServices @("postgres") -TimeoutSeconds 60
        Write-Host "[SEED] Running idempotent synthetic demo seed via synthetic-seed container..."
        Invoke-Compose -ComposeArgs @("run", "--rm", "--no-deps", "synthetic-seed") -Profiles @("synthetic-seed")
    }

    "backup" {
        Assert-EnvReady
        Wait-ForHealth -RequiredServices @("postgres") -TimeoutSeconds 60
        New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
        $envMap = Read-EnvMap $EnvFile
        $pgUser = $envMap["POSTGRES_ADMIN_USER"]
        $pgDb = $envMap["POSTGRES_DB"]
        $stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
        $outPath = Join-Path $BackupDir "medivora_local_${stamp}.dump"
        $containerTmp = "/tmp/medivora_local_${stamp}.dump"

        Write-Host "[BACKUP] Creating PostgreSQL custom-format dump -> $outPath ..."
        Invoke-Compose -ComposeArgs @("exec", "-T", "postgres", "pg_dump", "-U", $pgUser, "-d", $pgDb, "-Fc", "-f", $containerTmp)
        & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal cp "postgres:${containerTmp}" $outPath
        if ($LASTEXITCODE -ne 0) { throw "docker compose cp failed for backup" }
        Invoke-Compose -ComposeArgs @("exec", "-T", "postgres", "rm", "-f", $containerTmp)
        $size = (Get-Item $outPath).Length
        Write-Host "[OK] Backup created: $outPath ($size bytes)"
    }

    "restore" {
        Assert-EnvReady
        if (-not $BackupFile -or (-not (Test-Path $BackupFile))) {
            throw "Valid -BackupFile path is required for restore."
        }
        Wait-ForHealth -RequiredServices @("postgres") -TimeoutSeconds 60
        $envMap = Read-EnvMap $EnvFile
        $pgUser = $envMap["POSTGRES_ADMIN_USER"]
        $pgDb = $envMap["POSTGRES_DB"]
        $containerTmp = "/tmp/medivora_local_restore.dump"

        Write-Host "[RESTORE] Restoring PostgreSQL dump from $BackupFile ..."
        & docker compose -p $ProjectName --env-file $EnvFile -f $ComposeProd -f $ComposeLocal cp $BackupFile "postgres:${containerTmp}"
        if ($LASTEXITCODE -ne 0) { throw "docker compose cp failed for restore" }
        Invoke-Compose -ComposeArgs @("exec", "-T", "postgres", "pg_restore", "--clean", "--if-exists", "--no-owner", "-U", $pgUser, "-d", $pgDb, $containerTmp)
        Invoke-Compose -ComposeArgs @("exec", "-T", "postgres", "rm", "-f", $containerTmp)
        Write-Host "[OK] Restore completed cleanly."
    }

    "reset-demo" {
        Assert-EnvReady
        if (-not $Confirm) {
            throw "Refusing destructive reset-demo without explicit -Confirm flag."
        }
        Write-Host "[RESET] Dropping medivora-local containers and persistent volumes..."
        Invoke-Compose -ComposeArgs @("down", "-v") -Profiles @("mlops", "observability", "synthetic-seed")
        & $PSCommandPath -Action start -Mode $Mode
        & $PSCommandPath -Action seed
        Write-Host "[OK] Demo environment reset and re-seeded cleanly."
    }
}
