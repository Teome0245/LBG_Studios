<#
.SYNOPSIS
    Bench isole Qwen4-35B-A3B sur Windows .10 (:8086) avec cache experts VRAM, FlashAttention et brouillon MTP.
    Ne touche JAMAIS a Strata prod (:8080).
#>
param(
    [string]$ModelPath = "",
    [string]$ModelsDir = "E:\llama_models\qwen4",
    [string]$LlamaServerPath = "C:\llama_cpp\llama-server.exe",
    [int]$Port = 8086,
    [int]$MoeCacheMiB = 7000,
    [int]$CtxSize = 49152,
    [int]$BatchSize = 512,
    [int]$UBatchSize = 512,
    [switch]$NoFlashAttn,
    [switch]$NoMtp,
    [switch]$SweepProfiles,
    [string]$OutJson = "A:\LBG_Studios\transfert_temp\bench_qwen4_mtp_win10.json",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

function Resolve-Qwen4Model([string]$ExplicitPath, [string]$SearchDir) {
    if ($ExplicitPath -and (Test-Path -LiteralPath $ExplicitPath)) {
        return $ExplicitPath
    }
    if (-not (Test-Path -LiteralPath $SearchDir)) {
        return ""
    }
    foreach ($pattern in @("*IQ3_XXS*.gguf", "*IQ2_XS*.gguf", "*.gguf")) {
        $match = Get-ChildItem -LiteralPath $SearchDir -Filter $pattern -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match) {
            return $match.FullName
        }
    }
    return ""
}

function Build-ServerArgs(
    [string]$ModelArg,
    [int]$CacheMiB,
    [int]$ContextSize,
    [int]$Batch,
    [int]$UBatch,
    [bool]$UseFlashAttn,
    [bool]$UseMtp,
    [int]$Threads,
    [int]$ListenPort
) {
    $argsList = @(
        "-m", $ModelArg,
        "--cpu-moe",
        "--moe-cache-mib", "$CacheMiB",
        "--moe-cache-cpu-share", "0.9",
        "-lm", "none",
        "-c", "$ContextSize",
        "-b", "$Batch",
        "-ub", "$UBatch",
        "-np", "1",
        "-fit", "off",
        "-ctk", "q8_0",
        "-ctv", "q8_0",
        "-t", "$Threads",
        "--jinja"
    )
    if ($UseFlashAttn) {
        $argsList += @("-fa", "on")
    }
    if ($UseMtp) {
        $argsList += @("--spec-type", "draft-mtp", "--spec-draft-n-max", "2")
    }
    $argsList += @(
        "--temp", "1.0",
        "--top-p", "0.95",
        "--top-k", "20",
        "--min-p", "0",
        "--host", "127.0.0.1",
        "--port", "$ListenPort"
    )
    return $argsList
}

$ResolvedModel = Resolve-Qwen4Model -ExplicitPath $ModelPath -SearchDir $ModelsDir
$Threads = [Math]::Max(4, [Environment]::ProcessorCount - 2)
$ModelArg = if ($ResolvedModel) { $ResolvedModel } else { "<MODEL_GGUF_NON_TROUVE>" }

$Profiles = if ($SweepProfiles) {
    @(
        @{ name = "moe7000_mtp_on";  moe_cache_mib = 7000; use_mtp = $true;  flash_attn = (-not $NoFlashAttn) },
        @{ name = "moe7000_mtp_off"; moe_cache_mib = 7000; use_mtp = $false; flash_attn = (-not $NoFlashAttn) },
        @{ name = "moe8500_mtp_on";  moe_cache_mib = 8500; use_mtp = $true;  flash_attn = (-not $NoFlashAttn) }
    )
} else {
    @(
        @{ name = "default"; moe_cache_mib = $MoeCacheMiB; use_mtp = (-not $NoMtp); flash_attn = (-not $NoFlashAttn) }
    )
}

$OutDir = Split-Path -Parent $OutJson
if ($OutDir -and -not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
}

if ($DryRun) {
    $DefaultArgs = Build-ServerArgs -ModelArg $ModelArg -CacheMiB $Profiles[0].moe_cache_mib -ContextSize $CtxSize -Batch $BatchSize -UBatch $UBatchSize -UseFlashAttn $Profiles[0].flash_attn -UseMtp $Profiles[0].use_mtp -Threads $Threads -ListenPort $Port
    $Plan = [ordered]@{
        dry_run = $true
        port = $Port
        llama_server = $LlamaServerPath
        model = $ResolvedModel
        sweep_profiles = [bool]$SweepProfiles
        profiles = $Profiles
        args = $DefaultArgs
    }
    $Plan | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $OutJson -Encoding UTF8
    Write-Host "[DRY-RUN] $LlamaServerPath $($DefaultArgs -join ' ')"
    exit 0
}

if (-not (Test-Path -LiteralPath $LlamaServerPath)) {
    throw "llama-server.exe introuvable : $LlamaServerPath"
}
if (-not $ResolvedModel) {
    throw "Aucun fichier GGUF Qwen4 trouve dans $ModelsDir"
}

$Prompts = @(
    @{ name = "discussion"; max_tokens = 200; text = "Explique en 3 phrases courtes l'interet d'un cache d'experts MoE en VRAM." },
    @{ name = "code_python"; max_tokens = 320; text = "Ecris une fonction Python pure fibonacci(n) avec memoisation et gestion n < 0." },
    @{ name = "json_tool_call"; max_tokens = 160; text = 'Reponds uniquement en JSON valide: {"tool":"ping","target":"192.168.0.110","timeout_s":2}' }
)

function Invoke-ProfileBench($Profile) {
    $ServerArgs = Build-ServerArgs -ModelArg $ResolvedModel -CacheMiB $Profile.moe_cache_mib -ContextSize $CtxSize -Batch $BatchSize -UBatch $UBatchSize -UseFlashAttn $Profile.flash_attn -UseMtp $Profile.use_mtp -Threads $Threads -ListenPort $Port
    $Proc = $null
    $Results = @()
    try {
        $Proc = Start-Process -FilePath $LlamaServerPath -ArgumentList $ServerArgs -PassThru -WindowStyle Hidden
        $Ready = $false
        for ($i = 0; $i -lt 120; $i++) {
            Start-Sleep -Seconds 2
            if ($Proc.HasExited) {
                throw "llama-server.exe arret premature profil=$($Profile.name) (exit=$($Proc.ExitCode))."
            }
            try {
                $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2 -ErrorAction Stop
                if ($h.status -eq "ok") {
                    $Ready = $true
                    break
                }
            } catch {}
        }
        if (-not $Ready) {
            throw "Timeout attente /health sur 127.0.0.1:$Port (profil=$($Profile.name))"
        }

        foreach ($p in $Prompts) {
            $Body = @{
                model = "qwen4-local-mtp"
                messages = @(@{ role = "user"; content = $p.text })
                max_tokens = $p.max_tokens
                temperature = 0.2
                chat_template_kwargs = @{ enable_thinking = $false }
            } | ConvertTo-Json -Depth 6

            $BodyBytes = [System.Text.Encoding]::UTF8.GetBytes($Body)
            $Sw = [Diagnostics.Stopwatch]::StartNew()
            $Resp = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/v1/chat/completions" -Method Post -ContentType "application/json; charset=utf-8" -Body $BodyBytes -TimeoutSec 180
            $Sw.Stop()
            $Elapsed = [Math]::Round($Sw.Elapsed.TotalSeconds, 3)
            $Content = [string]$Resp.choices[0].message.content
            $CompTokens = if ($Resp.usage -and $Resp.usage.completion_tokens) { [int]$Resp.usage.completion_tokens } else { 0 }
            $TokS = if ($Elapsed -gt 0 -and $CompTokens -gt 0) { [Math]::Round($CompTokens / $Elapsed, 2) } else { 0.0 }
            $EvalTokS = if ($Resp.timings -and $Resp.timings.predicted_per_second) { [Math]::Round([double]$Resp.timings.predicted_per_second, 2) } else { $TokS }
            $PromptTokS = if ($Resp.timings -and $Resp.timings.prompt_per_second) { [Math]::Round([double]$Resp.timings.prompt_per_second, 2) } else { 0.0 }
            $JsonValid = $null
            if ($p.name -eq "json_tool_call") {
                try {
                    $null = $Content.Trim() | ConvertFrom-Json -ErrorAction Stop
                    $JsonValid = $true
                } catch {
                    $JsonValid = $false
                }
            }
            $Results += [PSCustomObject][ordered]@{
                name = $p.name
                latency_s = $Elapsed
                completion_tokens = $CompTokens
                tok_s = $TokS
                eval_tok_s = $EvalTokS
                prompt_tok_s = $PromptTokS
                json_valid = $JsonValid
            }
        }
    }
    finally {
        if ($Proc -and -not $Proc.HasExited) {
            Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
            Write-Host "[CLEANUP] Process llama-server.exe ($($Proc.Id)) arrete (profil=$($Profile.name))."
        }
    }

    $AvgEval = 0.0
    if ($Results.Count -gt 0) {
        [double]$sum = 0.0
        foreach ($r in $Results) {
            $sum += [double]$r.eval_tok_s
        }
        $AvgEval = [Math]::Round($sum / $Results.Count, 2)
    }
    $JsonOk = ($Results | Where-Object { $_.name -eq "json_tool_call" } | Select-Object -First 1).json_valid -eq $true
    return [PSCustomObject][ordered]@{
        name = $Profile.name
        moe_cache_mib = $Profile.moe_cache_mib
        use_mtp = [bool]$Profile.use_mtp
        flash_attn = [bool]$Profile.flash_attn
        avg_eval_tok_s = $AvgEval
        json_valid = $JsonOk
        results = $Results
    }
}

$ProfileReports = @()
foreach ($prof in $Profiles) {
    Write-Host "[BENCH] Profil $($prof.name) (cache=$($prof.moe_cache_mib) MiB, mtp=$($prof.use_mtp), fa=$($prof.flash_attn))..."
    $res = Invoke-ProfileBench -Profile $prof
    Write-Host "[RESULT] profil=$($res.name) avg_eval=$($res.avg_eval_tok_s) tok/s json=$($res.json_valid)"
    $ProfileReports += $res
}

$Recommended = $ProfileReports | Where-Object { $_.json_valid } | Sort-Object -Property avg_eval_tok_s -Descending | Select-Object -First 1
if (-not $Recommended) {
    $Recommended = $ProfileReports | Sort-Object -Property avg_eval_tok_s -Descending | Select-Object -First 1
}

$Report = [ordered]@{
    ok = $true
    timestamp = (Get-Date).ToString("o")
    backend = "llama_cpp_mtp_8086"
    model = (Split-Path -Leaf $ResolvedModel)
    moe_cache_mib = $Recommended.moe_cache_mib
    ctx_size = $CtxSize
    batch_size = $BatchSize
    ubatch_size = $UBatchSize
    recommended_profile = $Recommended.name
    recommended_avg_eval_tok_s = $Recommended.avg_eval_tok_s
    profiles = $ProfileReports
    results = $Recommended.results
}
$Report | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $OutJson -Encoding UTF8
Write-Host "[OK] Rapport ecrit : $OutJson (recommande=$($Recommended.name) @ $($Recommended.avg_eval_tok_s) tok/s)"
