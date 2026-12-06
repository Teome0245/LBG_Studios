<#
.SYNOPSIS
    Installe et configure llama-server CUDA (llama.cpp :8085) sur Windows .10
    en réutilisant sans retéléchargement les poids GGUF déjà présents dans E:\ollama_models\blobs.
#>
param(
    [switch]$ForceUpdate,
    [string]$ModelsDir = "E:\llama_models",
    [string]$OllamaBlobsDir = "E:\ollama_models\blobs",
    [string]$InstallDir = "C:\llama_cpp",
    [int]$Port = 8085
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Test-IsGgufFile {
    param([string]$Path)
    try {
        $fs = [System.IO.File]::OpenRead($Path)
        try {
            $buf = New-Object byte[] 4
            $read = $fs.Read($buf, 0, 4)
            return ($read -eq 4 -and $buf[0] -eq 0x47 -and $buf[1] -eq 0x47 -and $buf[2] -eq 0x55 -and $buf[3] -eq 0x46)
        } finally {
            $fs.Dispose()
        }
    } catch {
        return $false
    }
}

function Link-Or-CopyFile {
    param([string]$Source, [string]$Dest)
    if (Test-Path $Dest) {
        $srcLen = (Get-Item $Source).Length
        $dstLen = (Get-Item $Dest).Length
        if ($srcLen -eq $dstLen) {
            Write-Host "[OK] Deja present : $Dest ($srcLen octets)"
            return
        }
        Remove-Item -Force $Dest
    }
    try {
        New-Item -ItemType HardLink -Path $Dest -Target $Source | Out-Null
        Write-Host "[OK] Hardlink 0 Go cree : $Dest -> $Source"
    } catch {
        Write-Host "[..] Hardlink indisponible, copie vers $Dest..."
        Copy-Item -Force $Source $Dest
        Write-Host "[OK] Copie terminee : $Dest"
    }
}

Write-Host "=== 1. Arret et desactivation Ollama sur .10 ==="
Stop-Process -Name "ollama*" -Force -ErrorAction SilentlyContinue
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
if (Test-Path $runKey) {
    Remove-ItemProperty -Path $runKey -Name "Ollama" -ErrorAction SilentlyContinue
}
Write-Host "[OK] Ollama arrete (E:\ollama_models conserve intact)"

Write-Host "=== 2. Preparation des dossiers & reutilisation GGUF 0 Go ==="
New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "downloads") | Out-Null

if (-not (Test-Path $OllamaBlobsDir)) {
    throw "Dossier blobs Ollama introuvable : $OllamaBlobsDir"
}

$modelSource = Get-ChildItem -Path $OllamaBlobsDir -Filter "sha256-64434f2da081*" -File -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $modelSource) {
    $candidates = Get-ChildItem -Path $OllamaBlobsDir -File | Where-Object { $_.Length -gt 3GB } | Sort-Object Length -Descending
    foreach ($cand in $candidates) {
        if (Test-IsGgufFile -Path $cand.FullName) {
            $modelSource = $cand
            break
        }
    }
}
if (-not $modelSource -or -not (Test-IsGgufFile -Path $modelSource.FullName)) {
    throw "Aucun GGUF principal valide (> 3 Go) trouve dans $OllamaBlobsDir"
}
$mainGguf = Join-Path $ModelsDir "gemma-4-abliterated-e4b-qat.gguf"
Link-Or-CopyFile -Source $modelSource.FullName -Dest $mainGguf

$mmprojGguf = Join-Path $ModelsDir "gemma-4-e4b-mmproj.gguf"
$mmprojSource = Get-ChildItem -Path $OllamaBlobsDir -Filter "sha256-ed22c2c5277b*" -File -ErrorAction SilentlyContinue | Select-Object -First 1
if ($mmprojSource -and (Test-IsGgufFile -Path $mmprojSource.FullName)) {
    Link-Or-CopyFile -Source $mmprojSource.FullName -Dest $mmprojGguf
} else {
    Write-Host "[INFO] Pas de mmproj GGUF detecte (mode texte seul pret)"
}

Write-Host "=== 3. Telechargement / Extraction llama.cpp CUDA 12.4 ==="
$serverExe = Join-Path $InstallDir "llama-server.exe"
if ($ForceUpdate -or -not (Test-Path $serverExe)) {
    $releases = @(Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10" -Headers @{ "User-Agent" = "LBG-Studios-Installer" })
    $release = $null
    $mainAsset = $null
    $cudartAsset = $null
    foreach ($rel in $releases) {
        $assets = @($rel.assets)
        $candMain = $assets | Where-Object { $_.name -match '^llama-.*-bin-win-cuda-12\.4-x64\.zip$' } | Select-Object -First 1
        $candCudart = $assets | Where-Object { $_.name -match '^cudart-llama-bin-win-cuda-12\.4-x64\.zip$' } | Select-Object -First 1
        if (-not $candMain) {
            $candMain = $assets | Where-Object { $_.name -match '^llama-.*-bin-win-cuda-12\.\d+-x64\.zip$' } | Select-Object -First 1
            $candCudart = $assets | Where-Object { $_.name -match '^cudart-llama-bin-win-cuda-12\.\d+-x64\.zip$' } | Select-Object -First 1
        }
        if ($candMain) {
            $release = $rel
            $mainAsset = $candMain
            $cudartAsset = $candCudart
            break
        }
    }
    if (-not $mainAsset) {
        throw "Archive llama.cpp Windows CUDA x64 introuvable dans les 10 dernieres releases GitHub"
    }

    $dlDir = Join-Path $InstallDir "downloads"
    foreach ($asset in @($cudartAsset, $mainAsset)) {
        if (-not $asset) { continue }
        $zipPath = Join-Path $dlDir $asset.name
        Write-Host "[..] Telechargement $($asset.name) ($($release.tag_name))..."
        & curl.exe -L -C - --retry 3 --fail -o $zipPath $asset.browser_download_url
        if ($LASTEXITCODE -ne 0) {
            throw "Echec curl.exe pour $($asset.browser_download_url)"
        }
        Write-Host "[..] Extraction $($asset.name)..."
        Expand-Archive -Path $zipPath -DestinationPath $InstallDir -Force
    }

    if (-not (Test-Path $serverExe)) {
        $nested = Get-ChildItem -Path $InstallDir -Filter "llama-server.exe" -Recurse -File | Select-Object -First 1
        if ($nested) {
            Copy-Item -Force (Join-Path $nested.DirectoryName "*") $InstallDir -Recurse
        }
    }
    if (-not (Test-Path $serverExe)) {
        throw "llama-server.exe introuvable apres extraction dans $InstallDir"
    }
    Write-Host "[OK] llama-server.exe pret dans $InstallDir"
} else {
    Write-Host "[OK] llama-server.exe deja present : $serverExe"
}

Write-Host "=== 4. Pare-feu Windows LAN ($Port) ==="
$ruleName = "Llama-Server LAN $Port"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
    Write-Host "[OK] Regle pare-feu '$ruleName' creee"
} else {
    Write-Host "[OK] Regle pare-feu '$ruleName' deja active"
}

Write-Host "=== 5. Generation start_llama_server.ps1 & stop_llama_server.ps1 ==="
$startScript = Join-Path $InstallDir "start_llama_server.ps1"
$stopScript = Join-Path $InstallDir "stop_llama_server.ps1"

$startContent = @"
`$ErrorActionPreference = "Stop"
Stop-Process -Name "llama-server" -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

`$exe = "$serverExe"
`$model = "$mainGguf"
`$mmproj = "$mmprojGguf"
`$helpText = (& `$exe --help 2>&1 | Out-String)

`$argList = @(
    "-m", `$model,
    "-a", "huihui_ai/gemma-4-abliterated:E4b-qat,gemma4-e4b-96k:latest",
    "--host", "0.0.0.0",
    "--port", "$Port",
    "-ngl", "99",
    "-c", "32768",
    "-np", "1",
    "--flash-attn", "on",
    "-ctk", "q8_0",
    "-ctv", "q8_0",
    "--cache-reuse", "256",
    "--jinja",
    "--repeat-penalty", "1.12",
    "--min-p", "0.05"
)
if (Test-Path `$mmproj) {
    `$argList += @("--mmproj", `$mmproj)
}
if (`$helpText -match "--sleep-idle-seconds") {
    `$argList += @("--sleep-idle-seconds", "300")
}
if (`$helpText -match "--reasoning-budget") {
    `$argList += @("--reasoning-budget", "0")
}

Start-Process -FilePath `$exe -ArgumentList `$argList -WorkingDirectory "$InstallDir" -WindowStyle Hidden -RedirectStandardOutput "$InstallDir\llama-server.out.log" -RedirectStandardError "$InstallDir\llama-server.err.log"
Write-Host "[OK] llama-server demarre sur :$Port"
"@
Set-Content -Path $startScript -Value $startContent -Encoding UTF8

$stopContent = @"
Stop-Process -Name "llama-server" -Force -ErrorAction SilentlyContinue
Write-Host "[OK] llama-server arrete"
"@
Set-Content -Path $stopScript -Value $stopContent -Encoding UTF8

Write-Host "=== 6. Tache planifiee logon LBG-LlamaServer-$Port ==="
try {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startScript`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 0)
    Register-ScheduledTask -TaskName "LBG-LlamaServer-$Port" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Host "[OK] Tache planifiee LBG-LlamaServer-$Port enregistree"
} catch {
    Write-Warning "Tache planifiee non enregistree (relancer en admin si besoin) : $_"
}

Write-Host "=== 7. Demarrage & Smoke Test local (127.0.0.1:$Port/v1) ==="
& powershell -NoProfile -ExecutionPolicy Bypass -File $startScript

$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    try {
        $models = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/v1/models" -TimeoutSec 2
        if ($models.data) {
            $ready = $true
            $ids = ($models.data | ForEach-Object { $_.id }) -join ", "
            Write-Host "[OK] Pret en ${i}s — modeles : $ids"
            break
        }
    } catch {
    }
}
if (-not $ready) {
    Write-Host "--- Dernieres lignes llama-server.err.log ---"
    Get-Content (Join-Path $InstallDir "llama-server.err.log") -Tail 25 -ErrorAction SilentlyContinue
    throw "llama-server n'a pas repondu sur :$Port en 90s"
}

$body = @{
    model = "huihui_ai/gemma-4-abliterated:E4b-qat"
    messages = @(@{ role = "user"; content = "Reponds uniquement OK." })
    max_tokens = 8
    temperature = 0.0
    chat_template_kwargs = @{ enable_thinking = $false }
} | ConvertTo-Json -Depth 4

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$resp = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/v1/chat/completions" -Method Post -ContentType "application/json; charset=utf-8" -Body $body -TimeoutSec 30
$sw.Stop()
$reply = $resp.choices[0].message.content
Write-Host "[SMOKE OK] Reponse en $($sw.ElapsedMilliseconds) ms : $reply"
