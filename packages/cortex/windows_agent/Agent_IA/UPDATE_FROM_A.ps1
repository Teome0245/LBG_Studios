# Sync Agent_IA depuis A:\LBG_Studios (ou UNC) -> C:\Agent_IA + allowlist Documents + pypdf + restart
$ErrorActionPreference = "Stop"

$Src = $PSScriptRoot
if (-not $Src -or -not (Test-Path (Join-Path $Src "main.py"))) {
    $Src = "A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA"
}
$Dst = "C:\Agent_IA"

if (-not (Test-Path $Src)) {
    throw "Source introuvable : $Src (verifier le lecteur reseau A:)"
}
New-Item -ItemType Directory -Force -Path $Dst | Out-Null

$files = @(
    "main.py",
    "document_access.py",
    "requirements.txt",
    "agent_desktop.py",
    "comfyui_lifecycle.py",
    "llama_lifecycle.py",
    "pc_mode_lifecycle.py",
    "agent_admin.py",
    "face_parts_import_action.py",
    "mail_imap_preview.py",
    "boot_win10_stack.ps1",
    "start_strata.ps1",
    "stop_strata.ps1",
    "night_shutdown_win10.ps1",
    "morning_briefing_win10.ps1",
    "optimize_win10_startup.ps1",
    "setup_autologon_win10.ps1",
    "install_agent_ia_scheduled_tasks.ps1",
    "start_agent.ps1",
    "restart_agent.ps1",
    "start_comfyui.ps1",
    "agent_ia_process.ps1",
    "comfyui_process.ps1"
)
foreach ($f in $files) {
    $srcPath = Join-Path $Src $f
    if (Test-Path $srcPath) {
        Copy-Item -Force $srcPath (Join-Path $Dst $f)
        Write-Host "[OK] Copie $f"
    }
}

# Ajouter C:\Users\sdesh\Documents dans LBG_DESKTOP_FILE_ALLOWLIST_DIRS (sans ecraser les autres secrets)
$envPath = Join-Path $Dst "desktop.env"
$docsDir = Join-Path $env:USERPROFILE "Documents"
if (Test-Path $envPath) {
    $lines = Get-Content $envPath -Encoding UTF8
    $found = $false
    $newLines = foreach ($line in $lines) {
        if ($line -match '^\s*LBG_DESKTOP_FILE_ALLOWLIST_DIRS\s*=\s*(.*)$') {
            $found = $true
            $cur = $Matches[1].Trim()
            $parts = @()
            if ($cur) { $parts = @($cur.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
            if ($parts -notcontains $docsDir) {
                $parts += $docsDir
                Write-Host "[OK] Allowlist mise a jour : $($parts -join ',')"
            } else {
                Write-Host "[OK] Allowlist contient deja $docsDir"
            }
            "LBG_DESKTOP_FILE_ALLOWLIST_DIRS=$($parts -join ',')"
        } else {
            $line
        }
    }
    if (-not $found) {
        $newLines += "LBG_DESKTOP_FILE_ALLOWLIST_DIRS=C:\Users\Public,$docsDir"
        Write-Host "[OK] Ligne LBG_DESKTOP_FILE_ALLOWLIST_DIRS ajoutee"
    }
    Set-Content -Path $envPath -Value $newLines -Encoding UTF8
}

# Installer pypdf (lecture .pdf)
$py = "C:\Python\Python314\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
Write-Host "[..] Verification pypdf..."
& $py -m pip install -q pypdf

# Redemarrer Agent_IA en session bureau
$restartPs1 = Join-Path $Dst "restart_agent.ps1"
if (Test-Path $restartPs1) {
    Write-Host "[..] Redemarrage Agent_IA..."
    powershell -NoProfile -ExecutionPolicy Bypass -File $restartPs1
}
Start-Sleep -Seconds 2
try {
    $h = Invoke-RestMethod "http://127.0.0.1:5005/healthz" -TimeoutSec 5
    Write-Host "[OK] healthz status=$($h.status) allowlist=$($h.desktop.file_allowlist_dirs_preview -join ', ')"
} catch {
    Write-Warning "healthz non joignable : $_"
}
