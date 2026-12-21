# Installe l'orchestrateur unique de demarrage Windows .10 (Option 3: 0 Go VRAM au boot)
# + redemarrages Agent_IA (:5005) matin/soir pour l'utilisateur courant (session interactive).
# - Nettoie les doublons HKCU\Run, shell:startup et anciennes taches (logon doublons, LlamaServer)
# - Pas de compte SYSTEM / Session 0
# - Lanceurs PowerShell -WindowStyle Hidden (pas de fenetre cmd)
#
# Usage (depuis ta session sdesh, PowerShell) :
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\install_agent_ia_scheduled_tasks.ps1

$ErrorActionPreference = "Stop"
$agentDir = "C:\Agent_IA"
$bootPs1 = Join-Path $agentDir "boot_win10_stack.ps1"
$startPs1 = Join-Path $agentDir "start_agent.ps1"
$restartPs1 = Join-Path $agentDir "restart_agent.ps1"
$comfyPs1 = Join-Path $agentDir "start_comfyui.ps1"

foreach ($p in @(
    $bootPs1,
    $startPs1,
    $restartPs1,
    $comfyPs1,
    (Join-Path $agentDir "agent_ia_process.ps1"),
    (Join-Path $agentDir "comfyui_process.ps1")
)) {
    if (-not (Test-Path $p)) { throw "Fichier manquant: $p" }
}

$sid = [int]([System.Diagnostics.Process]::GetCurrentProcess().SessionId)
if ($sid -le 0) {
    throw "Refuse installation depuis Session 0. Ouvre PowerShell dans ta session bureau et relance."
}

$user = $env:USERNAME
if (-not $user) { throw "USERNAME vide" }
$domainUser = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$user" } else { $user }

Get-ChildItem -Path $agentDir -Include *.cmd,*.ps1 -Recurse -ErrorAction SilentlyContinue |
    ForEach-Object { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue }

# 1. Nettoyage des doublons dans HKCU\Run
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
foreach ($valName in @("LBG_Agent_IA", "LBG_ComfyUI")) {
    $existingProp = Get-ItemProperty -Path $runKey -Name $valName -ErrorAction SilentlyContinue
    if ($null -ne $existingProp) {
        Remove-ItemProperty -Path $runKey -Name $valName -ErrorAction SilentlyContinue
        Write-Host "[CLEAN] Removed HKCU\Run\$valName"
    }
}

# 2. Nettoyage du doublon dans shell:startup
$startup = [Environment]::GetFolderPath("Startup")
$lnkPath = Join-Path $startup "LBG Agent_IA.lnk"
if (Test-Path $lnkPath) {
    Remove-Item -LiteralPath $lnkPath -Force -ErrorAction SilentlyContinue
    Write-Host "[CLEAN] Removed startup shortcut: $lnkPath"
}

function Remove-LbgTask([string]$name) {
    $existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "[CLEAN] Removed old task: $name"
    }
}

# 3. Nettoyage des anciennes taches de logon / llama-server (Option 3: BootStack unique, 0 Go VRAM)
foreach ($oldTask in @(
    "LBG-AgentIA-logon",
    "LBG-ComfyUI-logon",
    "LBG-LlamaServer-8085",
    "LBG-LlamaServer-logon"
)) {
    Remove-LbgTask $oldTask
}

function Register-LbgUserTask {
    param(
        [string]$Name,
        [string]$ScriptPath,
        [object]$Trigger
    )
    Remove-LbgTask $Name
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument (
        "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ScriptPath`""
    )
    $principal = New-ScheduledTaskPrincipal -UserId $domainUser -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $Trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Host "OK task $Name user=$domainUser Interactive Limited"
}

$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $domainUser
$morningTrigger = New-ScheduledTaskTrigger -Daily -At 08:00
$eveningTrigger = New-ScheduledTaskTrigger -Daily -At 20:00

Register-LbgUserTask -Name "LBG-Win10-BootStack" -ScriptPath $bootPs1 -Trigger $logonTrigger
Register-LbgUserTask -Name "LBG-AgentIA-restart-morning" -ScriptPath $restartPs1 -Trigger $morningTrigger
Register-LbgUserTask -Name "LBG-AgentIA-restart-evening" -ScriptPath $restartPs1 -Trigger $eveningTrigger

Write-Host ""
Write-Host "Verification:"
Get-ScheduledTask -TaskName "LBG-Win10-*", "LBG-AgentIA-*" -ErrorAction SilentlyContinue | ForEach-Object {
    "{0}  user={1}  logon={2}  run={3}  state={4}" -f $_.TaskName, $_.Principal.UserId, $_.Principal.LogonType, $_.Principal.RunLevel, $_.State
}
