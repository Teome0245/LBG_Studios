# Lanceur Strata prod (:8080) a la demande via preset existant (pilote par Agent_IA :5005).
# Preserve la cle Bearer prod du preset (NE PAS ajouter --no-api-key ni --new-key).
#
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\start_strata.ps1

$ErrorActionPreference = "Stop"
$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
$envFile = Join-Path $agentDir "desktop.env"
$agentLog = Join-Path $logDir "strata_agent.log"
$outLog = Join-Path $logDir "strata.out.log"
$errLog = Join-Path $logDir "strata.err.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-StrataLog {
    param([string]$Message)
    $ts = Get-Date -Format "s"
    Add-Content -Path $agentLog -Value "[$ts] $Message" -Encoding ASCII
}

function Read-DesktopEnvMap {
    param([string]$Path)
    $map = @{}
    if (-not (Test-Path $Path)) { return $map }
    Get-Content -LiteralPath $Path -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) { return }
        $k = $line.Substring(0, $idx).Trim()
        $v = $line.Substring($idx + 1).Trim()
        $map[$k] = $v
    }
    return $map
}

function Resolve-StrataExe {
    param([hashtable]$Cfg)
    if ($Cfg["LBG_STRATA_EXE"] -and (Test-Path $Cfg["LBG_STRATA_EXE"])) {
        return $Cfg["LBG_STRATA_EXE"]
    }
    $cmd = Get-Command strata -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) {
        return $cmd.Source
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Strata\terminal\current\bin\strata.cmd"),
        (Join-Path $env:LOCALAPPDATA "Strata\strata.exe"),
        (Join-Path $env:USERPROFILE ".local\bin\strata.exe"),
        (Join-Path $env:USERPROFILE ".cargo\bin\strata.exe")
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) {
            return $c
        }
    }
    return $null
}

$cfg = Read-DesktopEnvMap -Path $envFile

$port = 8080
if ($cfg["LBG_STRATA_PORT"] -match "^\d+$") {
    $port = [int]$cfg["LBG_STRATA_PORT"]
}

$preset = "UD-IQ3_XXS 128K"
if ($cfg["LBG_STRATA_PRESET"]) {
    $preset = $cfg["LBG_STRATA_PRESET"].Trim()
}

# 1. Deja a l'ecoute sur le port cible -> no-op
$existingConn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($existingConn) {
    Write-StrataLog "Strata already listening on port $port"
    Write-Output "Strata already listening on $port"
    exit 0
}

# 2. Resoudre l'executable strata
$strataExe = Resolve-StrataExe -Cfg $cfg
if (-not $strataExe) {
    Write-StrataLog "ERROR: strata executable not found"
    Write-Error "Strata CLI introuvable (PATH, LOCALAPPDATA\Strata\terminal\current\bin\strata.cmd, .local\bin, .cargo\bin)."
    exit 2
}

# 3. Arguments Strata (preset prod conserve modele + cle Bearer)
$argList = @(
    "launch",
    "--preset", $preset,
    "--port", "$port",
    "--access", "lan",
    "--no-tui",
    "--yes"
)
if ($cfg["LBG_STRATA_EXTRA_ARGS"]) {
    $extra = @($cfg["LBG_STRATA_EXTRA_ARGS"] -split "\s+" | Where-Object { $_ })
    $argList += $extra
}

Write-StrataLog ("Starting exe={0} port={1} preset='{2}'" -f $strataExe, $port, $preset)

# Appel direct avec $ErrorActionPreference="Continue" pour gerer correctement .cmd + espaces
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$rc = 0
try {
    & $strataExe @argList 1> $outLog 2> $errLog
    $rc = $LASTEXITCODE
} catch {
    Add-Content -Path $errLog -Value ("EXCEPTION: " + $_.Exception.Message) -Encoding ASCII
    $rc = 1
} finally {
    $ErrorActionPreference = $prevEap
}

Write-StrataLog ("Strata launch exited rc={0} port={1} preset='{2}'" -f $rc, $port, $preset)
if ($rc -ne 0) {
    Write-Error ("Strata launch failed rc={0} - voir {1} et {2}" -f $rc, $outLog, $errLog)
    exit $rc
}
Write-Output ("Strata launch ok port={0} preset='{1}'" -f $port, $preset)
exit 0
