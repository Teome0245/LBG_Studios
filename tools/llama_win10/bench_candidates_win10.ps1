<#
.SYNOPSIS
    Kit 1-clic isole Windows .10 pour benchmarker Cascade-3-30B-A3B, Agent-Venus-35BA3B et QEngine v2.7.1.
    Ne touche JAMAIS a Strata prod (:8080) ni au boot Option 3 (0 Go VRAM au boot).
    ASCII pur pour compatibilite Windows PowerShell 5.1.
#>
param(
    [ValidateSet("cascade3", "agent_venus", "qengine", "all")]
    [string]$Candidate = "all",
    [switch]$DownloadIfMissing,
    [string]$ModelsRoot = "E:\llama_models",
    [string]$LlamaServerPath = "C:\llama_cpp\llama-server.exe",
    [string]$QEngineDir = "C:\QEngine",
    [int]$Port = 8086,
    [int]$QEnginePort = 8087,
    [int]$MoeCacheMiB = 7000,
    [int]$CtxSize = 32768,
    [int]$LoadTimeoutSec = 360,
    [string]$OutJson = "A:\LBG_Studios\transfert_temp\bench_candidates_win10.json",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Download-Resumable {
    param([string]$Url, [string]$DestPath, [long]$ExpectedBytes, [string]$Label)
    $parent = Split-Path -Parent $DestPath
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $existingSize = [long]0
    if (Test-Path -LiteralPath $DestPath) {
        $existingSize = [long](Get-Item -LiteralPath $DestPath).Length
        if ($ExpectedBytes -gt 0 -and $existingSize -eq $ExpectedBytes) {
            Write-Host "[OK] Deja present et complet : $Label ($([math]::Round($existingSize / 1GB, 2)) Go)" -ForegroundColor Green
            return
        }
        Write-Host "[..] Reprise : $Label ($([math]::Round($existingSize / 1MB, 1)) Mo)" -ForegroundColor Yellow
    } else {
        Write-Host "[..] Telechargement : $Label ($([math]::Round($ExpectedBytes / 1GB, 2)) Go)..." -ForegroundColor Cyan
    }
    if ($ExpectedBytes -gt 0) {
        $remainingBytes = [Math]::Max([long]0, $ExpectedBytes - $existingSize)
        $safetyMargin = [long](512 * 1024 * 1024)
        $requiredBytes = $remainingBytes + $safetyMargin
        $rootPath = [System.IO.Path]::GetPathRoot($DestPath)
        $driveLetter = if ($rootPath) { $rootPath.TrimEnd('\', ':') } else { "" }
        if ($driveLetter) {
            $drive = Get-PSDrive -Name $driveLetter -PSProvider FileSystem -ErrorAction SilentlyContinue
            if ($drive -and $drive.Free -lt $requiredBytes) {
                $freeGb = [math]::Round($drive.Free / 1GB, 2)
                $reqGb = [math]::Round($requiredBytes / 1GB, 2)
                throw "Espace disque insuffisant sur ${driveLetter}: (libre: $freeGb Go, requis avec marge 512 Mo: $reqGb Go) pour $Label"
            }
        }
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & curl.exe -L -C - --retry 5 --retry-delay 3 --fail --progress-bar -o $DestPath $Url
        $curlRc = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($curlRc -ne 0) {
        throw "Echec curl.exe ($curlRc) pour $Label"
    }
    $finalSize = (Get-Item -LiteralPath $DestPath).Length
    if ($ExpectedBytes -gt 0 -and $finalSize -ne $ExpectedBytes) {
        throw "Taille inattendue pour $Label : recu $finalSize, attendu $ExpectedBytes"
    }
    Write-Host "[OK] Valide : $Label ($([math]::Round($finalSize / 1GB, 2)) Go)" -ForegroundColor Green
}

function Get-LlamaServerHelp([string]$ExePath) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        return (& $ExePath --help 2>&1) -join "`n"
    } catch {
        return ""
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

$CandidateSpecs = [ordered]@{
    cascade3 = [PSCustomObject]@{
        name = "cascade3"
        engine = "llama.cpp"
        repo = "bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF"
        filename = "Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf"
        expected_bytes = [long]18272333056
        local_dir = (Join-Path $ModelsRoot "cascade3")
        port = $Port
    }
    agent_venus = [PSCustomObject]@{
        name = "agent_venus"
        engine = "llama.cpp"
        repo = "bartowski/Agent-Venus-35BA3B-GGUF"
        filename = "Agent-Venus-35BA3B-IQ2_XS.gguf"
        expected_bytes = [long]23586058400
        local_dir = (Join-Path $ModelsRoot "agent_venus")
        port = $Port
    }
    qengine = [PSCustomObject]@{
        name = "qengine"
        engine = "qengine"
        repo = "bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine"
        filename = ""
        expected_bytes = [long]0
        local_dir = (Join-Path $ModelsRoot "qwen4_qengine")
        port = $QEnginePort
    }
}

$Prompts = @(
    [PSCustomObject]@{ name = "discussion"; max_tokens = 180; text = "Explique en 3 phrases courtes la difference entre KV-cache reduit et cache experts MoE en VRAM." },
    [PSCustomObject]@{ name = "code_python"; max_tokens = 280; text = "Ecris une fonction Python pure fibonacci(n) avec memoisation et gestion n < 0 par ValueError." },
    [PSCustomObject]@{ name = "json_tool_call"; max_tokens = 120; text = 'Reponds uniquement en JSON valide: {"tool":"ping","target":"192.168.0.110","timeout_s":2}' }
)

function Test-ComfyUiBusy {
    try {
        $q = Invoke-RestMethod -Uri "http://127.0.0.1:8188/queue" -TimeoutSec 2
        if ($q.queue_running.Count -gt 0 -or $q.queue_pending.Count -gt 0) {
            return $true
        }
    } catch {
        return $false
    }
    return $false
}

function Wait-HttpReady(
    [string]$BaseUrl,
    [System.Diagnostics.Process]$Process,
    [int]$TimeoutSec = 360
) {
    $start = Get-Date
    $deadline = $start.AddSeconds($TimeoutSec)
    $lastReport = -15
    while ((Get-Date) -lt $deadline) {
        if ($Process -and $Process.HasExited) {
            return "exited:$($Process.ExitCode)"
        }
        try {
            $resp = Invoke-WebRequest -Uri "$BaseUrl/health" -TimeoutSec 2 -UseBasicParsing
            if ($resp.StatusCode -eq 200) { return "ready" }
        } catch {
            try {
                $resp2 = Invoke-WebRequest -Uri "$BaseUrl/v1/models" -TimeoutSec 2 -UseBasicParsing
                if ($resp2.StatusCode -eq 200) { return "ready" }
            } catch {}
        }
        $elapsed = [int]((Get-Date) - $start).TotalSeconds
        if (($elapsed - $lastReport) -ge 15) {
            $lastReport = $elapsed
            $ramInfo = ""
            if ($Process) {
                try {
                    $Process.Refresh()
                    $ramGb = [math]::Round($Process.WorkingSet64 / 1GB, 2)
                    $ramInfo = " (RAM llama-server: $ramGb Go)"
                } catch {}
            }
            Write-Host "[wait] ${elapsed}s/${TimeoutSec}s - chargement modele en cours$ramInfo..." -ForegroundColor DarkGray
        }
        Start-Sleep -Seconds 1
    }
    return "server_timeout"
}

function Get-LogTail([string]$LogPath, [int]$Lines = 15) {
    if (-not (Test-Path -LiteralPath $LogPath)) {
        return ""
    }
    try {
        return ((Get-Content -LiteralPath $LogPath -Tail $Lines -ErrorAction Stop) -join "`n").Trim()
    } catch {
        return ""
    }
}

function Test-JsonToolText([string]$Text) {
    $raw = ($Text -as [string]).Trim()
    if ($raw.StartsWith('```')) {
        $lines = $raw -split "`r?`n"
        if ($lines.Length -ge 2) {
            $endIdx = if ($lines[$lines.Length - 1].Trim().StartsWith('```')) { $lines.Length - 2 } else { $lines.Length - 1 }
            $raw = ($lines[1..$endIdx] -join "`n").Trim()
        }
    }
    try {
        $obj = $raw | ConvertFrom-Json -ErrorAction Stop
        return ($null -ne $obj.tool)
    } catch {
        return $false
    }
}

$Selected = if ($Candidate -eq "all") { @("cascade3", "agent_venus", "qengine") } else { @($Candidate) }
$OutDir = Split-Path -Parent $OutJson
if ($OutDir -and -not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
}

if ($DryRun) {
    $Plan = [PSCustomObject]@{
        dry_run = $true
        selected = $Selected
        specs = $CandidateSpecs
        llama_server = $LlamaServerPath
        qengine_dir = $QEngineDir
    }
    $Plan | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $OutJson -Encoding UTF8
    Write-Host "[DRY-RUN] Plan ecrit dans $OutJson"
    exit 0
}

if (Test-ComfyUiBusy) {
    Write-Error "ComfyUI (:8188) est actif sur le GPU. Annulation propre."
    exit 2
}

$Threads = [Math]::Max(4, [Environment]::ProcessorCount - 2)
$ResultsList = New-Object System.Collections.ArrayList

foreach ($key in $Selected) {
    $spec = $CandidateSpecs[$key]
    Write-Host "=== Candidat: $($spec.name) ($($spec.engine)) ==="
    if (-not (Test-Path -LiteralPath $spec.local_dir)) {
        New-Item -ItemType Directory -Force -Path $spec.local_dir | Out-Null
    }

    $stdoutLog = Join-Path $OutDir "bench_$($spec.name)_stdout.log"
    $stderrLog = Join-Path $OutDir "bench_$($spec.name)_stderr.log"
    if (Test-Path -LiteralPath $stdoutLog) { Remove-Item -LiteralPath $stdoutLog -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $stderrLog) { Remove-Item -LiteralPath $stderrLog -Force -ErrorAction SilentlyContinue }

    if ($spec.engine -eq "llama.cpp") {
        $modelFile = Join-Path $spec.local_dir $spec.filename
        $needsDownload = (-not (Test-Path -LiteralPath $modelFile))
        if (-not $needsDownload -and $spec.expected_bytes -gt 0) {
            $curBytes = (Get-Item -LiteralPath $modelFile).Length
            if ($curBytes -ne $spec.expected_bytes) {
                if ($DownloadIfMissing) {
                    $needsDownload = $true
                } else {
                    Write-Host "[SKIP] Modele incomplet ($curBytes / $($spec.expected_bytes) octets) : $modelFile (relancer avec -DownloadIfMissing)" -ForegroundColor Yellow
                    [void]$ResultsList.Add([PSCustomObject]@{ candidate = $spec.name; model = $spec.filename; status = "incomplete_model"; avg_eval_tok_s = 0; avg_prompt_tok_s = 0; results = @() })
                    continue
                }
            }
        }
        if ($needsDownload) {
            if ($DownloadIfMissing) {
                $hfUrl = "https://huggingface.co/$($spec.repo)/resolve/main/$($spec.filename)"
                Download-Resumable -Url $hfUrl -DestPath $modelFile -ExpectedBytes $spec.expected_bytes -Label $spec.filename
            } else {
                Write-Host "[SKIP] Modele absent: $modelFile (relancer avec -DownloadIfMissing)"
                [void]$ResultsList.Add([PSCustomObject]@{ candidate = $spec.name; model = $spec.filename; status = "missing_model"; avg_eval_tok_s = 0; avg_prompt_tok_s = 0; results = @() })
                continue
            }
        }
        if (-not (Test-Path -LiteralPath $LlamaServerPath)) {
            [void]$ResultsList.Add([PSCustomObject]@{ candidate = $spec.name; model = $spec.filename; status = "missing_llama_server"; avg_eval_tok_s = 0; avg_prompt_tok_s = 0; results = @() })
            continue
        }
        $helpText = Get-LlamaServerHelp -ExePath $LlamaServerPath
        $hasMoeCache = $helpText -match "--moe-cache-mib"
        $hasMoeCpuShare = $helpText -match "--moe-cache-cpu-share"
        $hasLoadMode = ($helpText -match "--load-mode") -or ($helpText -match "(?m)\s-lm[,\s]")
        $hasFit = ($helpText -match "--fit") -or ($helpText -match "(?m)\s-fit[,\s]")
        if ($spec.name -eq "cascade3") {
            # Profil Nemotron-H (Mamba-2 + MoE + Attention) : -lm none + -fit off sans -ctk/-ctv q8_0
            $serverArgs = @(
                "-m", $modelFile,
                "-ngl", "99",
                "--cpu-moe"
            )
            if ($hasMoeCache -and $MoeCacheMiB -gt 0) {
                $serverArgs += @("--moe-cache-mib", "$MoeCacheMiB")
                if ($hasMoeCpuShare) {
                    $serverArgs += @("--moe-cache-cpu-share", "0.9")
                }
            }
            if ($hasLoadMode) {
                $serverArgs += @("-lm", "none")
            }
            if ($hasFit) {
                $serverArgs += @("-fit", "off")
            }
            $serverArgs += @(
                "-c", "$CtxSize",
                "-b", "512", "-ub", "512",
                "-np", "1",
                "-fa", "on", "-t", "$Threads", "--jinja",
                "--host", "127.0.0.1", "--port", "$($spec.port)"
            )
        } else {
            # Profil base Qwen4 MoE (agent_venus)
            $serverArgs = @(
                "-m", $modelFile,
                "--cpu-moe"
            )
            if ($hasMoeCache -and $MoeCacheMiB -gt 0) {
                $serverArgs += @("--moe-cache-mib", "$MoeCacheMiB")
                if ($hasMoeCpuShare) {
                    $serverArgs += @("--moe-cache-cpu-share", "0.9")
                }
            }
            if ($hasLoadMode) {
                $serverArgs += @("-lm", "none")
            }
            if ($hasFit) {
                $serverArgs += @("-fit", "off")
            }
            $serverArgs += @(
                "-c", "$CtxSize",
                "-b", "512", "-ub", "512",
                "-np", "1",
                "-ctk", "q8_0", "-ctv", "q8_0",
                "-fa", "on", "-t", "$Threads", "--jinja",
                "--host", "127.0.0.1", "--port", "$($spec.port)"
            )
        }
        Write-Host "[$($spec.name)] Lancement: $LlamaServerPath $($serverArgs -join ' ')"
        $proc = Start-Process -FilePath $LlamaServerPath -ArgumentList $serverArgs -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
    } else {
        $qExe = Join-Path $QEngineDir "qengine.exe"
        if (-not (Test-Path -LiteralPath $qExe) -or -not (Test-Path -LiteralPath (Join-Path $spec.local_dir "config.json"))) {
            Write-Host "[SKIP] QEngine ou checkpoint absent ($qExe / $($spec.local_dir))"
            Write-Host "       Binaire Windows : https://github.com/bpx03/QEngine/releases/tag/v2.7.1 (QEngine-2.7.1-win-x64.zip)"
            Write-Host "       Checkpoint (46 Go) : https://huggingface.co/$($spec.repo)"
            [void]$ResultsList.Add([PSCustomObject]@{ candidate = $spec.name; model = $spec.repo; status = "missing_qengine_or_model"; avg_eval_tok_s = 0; avg_prompt_tok_s = 0; results = @() })
            continue
        }
        $qArgs = @("--model", $spec.local_dir, "--port", "$($spec.port)")
        Write-Host "[$($spec.name)] Lancement: $qExe $($qArgs -join ' ')"
        $proc = Start-Process -FilePath $qExe -ArgumentList $qArgs -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
    }

    $baseUrl = "http://127.0.0.1:$($spec.port)"
    try {
        $readyState = Wait-HttpReady -BaseUrl $baseUrl -Process $proc -TimeoutSec $LoadTimeoutSec
        if ($readyState -ne "ready") {
            $errTail = Get-LogTail -LogPath $stderrLog -Lines 15
            Write-Host "[ERR] $($spec.name) non pret ($readyState). Log stderr ($stderrLog) :" -ForegroundColor Red
            if ($errTail) {
                Write-Host $errTail -ForegroundColor DarkRed
            } else {
                Write-Host "(stderr vide)" -ForegroundColor DarkGray
            }
            [void]$ResultsList.Add([PSCustomObject]@{
                candidate = $spec.name
                model = if ($spec.filename) { $spec.filename } else { $spec.repo }
                status = $readyState
                stderr_log = $stderrLog
                error_tail = $errTail
                avg_eval_tok_s = 0
                avg_prompt_tok_s = 0
                results = @()
            })
            continue
        }
        $promptResults = New-Object System.Collections.ArrayList
        $evalRates = New-Object System.Collections.ArrayList
        $promptRates = New-Object System.Collections.ArrayList
        foreach ($p in $Prompts) {
            $body = @{
                model = "local"
                messages = @(@{ role = "user"; content = $p.text })
                max_tokens = $p.max_tokens
                temperature = 0.2
                chat_template_kwargs = @{ enable_thinking = $false }
            } | ConvertTo-Json -Depth 6
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $resp = Invoke-RestMethod -Uri "$baseUrl/v1/chat/completions" -Method Post -ContentType "application/json; charset=utf-8" -Body $body -TimeoutSec 180
            $sw.Stop()
            $txt = [string]$resp.choices[0].message.content
            $ev = 0.0
            $pr = 0.0
            if ($resp.timings -and $resp.timings.predicted_per_second) { $ev = [double]$resp.timings.predicted_per_second }
            elseif ($resp.usage -and $resp.usage.completion_tokens -and $sw.Elapsed.TotalSeconds -gt 0) { $ev = [double]$resp.usage.completion_tokens / $sw.Elapsed.TotalSeconds }
            if ($resp.timings -and $resp.timings.prompt_per_second) { $pr = [double]$resp.timings.prompt_per_second }
            if ($ev -gt 0) { [void]$evalRates.Add($ev) }
            if ($pr -gt 0) { [void]$promptRates.Add($pr) }
            $evRound = [Math]::Round($ev, 2)
            $prRound = [Math]::Round($pr, 2)
            $jValid = if ($p.name -eq "json_tool_call") { Test-JsonToolText $txt } else { $null }
            $jSuffix = if ($null -ne $jValid) { " | json_valid=$jValid" } else { "" }
            Write-Host "[$($spec.name)] $($p.name) -> $evRound tok/s (prompt $prRound tok/s)$jSuffix" -ForegroundColor Cyan
            $item = [PSCustomObject]@{
                prompt = $p.name
                elapsed_s = [Math]::Round($sw.Elapsed.TotalSeconds, 3)
                eval_tok_s = $evRound
                prompt_tok_s = $prRound
                json_valid = $jValid
            }
            [void]$promptResults.Add($item)
        }
        $avgEv = if ($evalRates.Count -gt 0) { [Math]::Round((($evalRates | Measure-Object -Average).Average), 2) } else { 0 }
        $avgPr = if ($promptRates.Count -gt 0) { [Math]::Round((($promptRates | Measure-Object -Average).Average), 2) } else { 0 }
        Write-Host "[OK] $($spec.name) termine : eval moy = $avgEv tok/s | prompt moy = $avgPr tok/s" -ForegroundColor Green
        [void]$ResultsList.Add([PSCustomObject]@{
            candidate = $spec.name
            model = if ($spec.filename) { $spec.filename } else { $spec.repo }
            status = "completed"
            avg_eval_tok_s = $avgEv
            avg_prompt_tok_s = $avgPr
            results = @($promptResults)
        })
    } finally {
        if ($proc -and -not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }
    }
}

$Payload = [PSCustomObject]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    host = "win10"
    candidates = @($ResultsList)
}
$Payload | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $OutJson -Encoding UTF8
Write-Host "Rapport JSON ecrit dans $OutJson"
