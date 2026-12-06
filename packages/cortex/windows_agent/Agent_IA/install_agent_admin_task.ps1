# Installe et demarre l'instance Agent_IA Admin (:5006) en parallele de l'instance User (:5005).
# - Tourne en SYSTEM (RunLevel Highest) sans interferer avec la Session 1 de :5005
# - Genere C:\Agent_IA\admin.env avec un token fort aleatoire (si absent) et ACL restreinte
# - Ouvre le pare-feu Windows sur TCP 5006 UNIQUEMENT pour 192.168.0.100 et 192.168.0.143
#
# Usage (PowerShell Administrateur) :
#   powershell -NoProfile -ExecutionPolicy Bypass -File A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA\install_agent_admin_task.ps1

$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    throw "Ce script doit etre lance en PowerShell Administrateur."
}

$srcDir = $PSScriptRoot
if (-not $srcDir -or -not (Test-Path (Join-Path $srcDir "agent_admin.py"))) {
    $srcDir = "A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA"
}
$dstDir = "C:\Agent_IA"
New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $dstDir "logs") | Out-Null

# 1. Copier les fichiers Admin (si source != destination)
foreach ($f in @("agent_admin.py", "start_admin_agent.ps1", "restart_admin_agent.ps1", "admin.env.example")) {
    $s = Join-Path $srcDir $f
    $d = Join-Path $dstDir $f
    if (-not (Test-Path $s)) { throw "Fichier source manquant : $s" }
    if ([System.IO.Path]::GetFullPath($s) -ine [System.IO.Path]::GetFullPath($d)) {
        Copy-Item -Force $s $d
        Write-Host "[OK] Copie $f -> $dstDir"
    } else {
        Write-Host "[OK] $f deja present dans $dstDir"
    }
    Unblock-File -LiteralPath $d -ErrorAction SilentlyContinue
}

# 2. Generer admin.env si absent + restreindre les ACL
$envFile = Join-Path $dstDir "admin.env"
if (-not (Test-Path $envFile)) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $token = ([Convert]::ToBase64String($bytes) -replace '\+','-' -replace '/','_' -replace '=','')
    @(
        "LBG_ADMIN_PORT=5006",
        "LBG_ADMIN_TOKEN=$token",
        "LBG_ADMIN_ALLOWED_IPS=127.0.0.1,::1,192.168.0.10,192.168.0.100,192.168.0.143",
        "LBG_ADMIN_AUDIT_LOG=C:\Agent_IA\logs\admin_audit.jsonl"
    ) | Set-Content -Path $envFile -Encoding UTF8
    Write-Host "[OK] Token admin genere dans $envFile"
} else {
    Write-Host "[OK] $envFile deja present (conserve)"
}

# Durcir les permissions NTFS de admin.env (SID universels : SYSTEM + Administrateurs + utilisateur courant)
try {
    & icacls $envFile /inheritance:r /grant:r "*S-1-5-18:F" "*S-1-5-32-544:F" "$($env:USERNAME):R" | Out-Null
    Write-Host "[OK] ACL restreinte sur $envFile"
} catch {
    Write-Warning "ACL icacls non appliquee : $_"
}

# 3. Pare-feu Windows : TCP 5006 restreint aux hotes LAN autorises
$fwName = "LBG-AgentIA-Admin-5006"
Remove-NetFirewallRule -DisplayName $fwName -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName $fwName `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort 5006 `
    -RemoteAddress @("127.0.0.1", "192.168.0.100", "192.168.0.143") `
    -Action Allow `
    -Profile Private,Domain | Out-Null
Write-Host "[OK] Regle pare-feu $fwName (TCP 5006 -> .100, .143 uniquement)"

# 4. Arreter une eventuelle ancienne instance sur :5006
$old = Get-NetTCPConnection -LocalPort 5006 -State Listen -ErrorAction SilentlyContinue
if ($old) {
    foreach ($c in $old) {
        Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1
}

# 5. Enregistrer la tache planifiee SYSTEM / Highest au demarrage
$taskName = "LBG-AgentIA-Admin-startup"
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}
$startPs1 = Join-Path $dstDir "start_admin_agent.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument (
    "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startPs1`""
)
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Host "[OK] Tache planifiee enregistree : $taskName (SYSTEM / Highest)"

# 5b. Tache planifiee dediee a la relance de :5006 a la demande (declenchable par :5005)
$restartTaskName = "LBG-AgentIA-Admin-restart"
if (Get-ScheduledTask -TaskName $restartTaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $restartTaskName -Confirm:$false
}
$restartPs1 = Join-Path $dstDir "restart_admin_agent.ps1"
$restartAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument (
    "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$restartPs1`""
)
$restartSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5) `
    -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $restartTaskName -Action $restartAction -Principal $principal -Settings $restartSettings -Force | Out-Null
Write-Host "[OK] Tache planifiee enregistree : $restartTaskName (SYSTEM / Highest, a la demande)"

# Accorder Read + Execute (GRGX) sur uniquement LBG-AgentIA-Admin-restart a l'utilisateur bureau
try {
    $targetUser = if ($env:USERNAME -and $env:USERNAME -ne "SYSTEM" -and $env:USERNAME -notlike "*$") {
        $env:USERNAME
    } else {
        "sdesh"
    }
    $ntAccount = New-Object System.Security.Principal.NTAccount($targetUser)
    $userSid = $ntAccount.Translate([System.Security.Principal.SecurityIdentifier]).Value
    $schedSvc = New-Object -ComObject "Schedule.Service"
    $schedSvc.Connect()
    $taskObj = $schedSvc.GetFolder("\").GetTask($restartTaskName)
    $sddl = $taskObj.GetSecurityDescriptor(4)
    $ace = "(A;;GRGX;;;$userSid)"
    if ($sddl -notmatch [regex]::Escape($userSid)) {
        if ($sddl -match '^D:[^\(]*') {
            $newSddl = $sddl + $ace
        } else {
            $newSddl = "D:" + $ace
        }
        $taskObj.SetSecurityDescriptor($newSddl, 0)
        Write-Host "[OK] Droit GRGX accorde a $targetUser ($userSid) sur $restartTaskName"
    } else {
        Write-Host "[OK] Droit deja present pour $targetUser sur $restartTaskName"
    }
} catch {
    Write-Warning "ACL tache $restartTaskName non modifiee (le repli HTTP restart_self reste disponible) : $_"
}

# 6. Demarrer immediatement et verifier /healthz
Start-ScheduledTask -TaskName $taskName
$ok = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $h = Invoke-RestMethod "http://127.0.0.1:5006/healthz" -TimeoutSec 2
        if ($h.status -eq "ok") {
            Write-Host "[OK] Agent_IA Admin :5006 UP -> is_admin=$($h.is_admin) token_configured=$($h.token_configured) actions=$($h.actions_count)" -ForegroundColor Green
            $ok = $true
            break
        }
    } catch {}
}
if (-not $ok) {
    Write-Warning "Agent_IA Admin ne repond pas encore sur :5006 - verifier C:\Agent_IA\logs\agent_admin.err.log"
}

Write-Host ""
Write-Host "Recapitulatif taches Admin :"
Get-ScheduledTask -TaskName "LBG-AgentIA-Admin-*" -ErrorAction SilentlyContinue | ForEach-Object {
    "{0}  user={1}  run={2}  state={3}" -f $_.TaskName, $_.Principal.UserId, $_.Principal.RunLevel, $_.State
}
