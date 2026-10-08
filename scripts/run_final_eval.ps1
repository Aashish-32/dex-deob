# Final evaluation: B0-B3 x N repeats on every real-app dataset, from the eval-v2 code.
#
# Resumable: an app whose output already has ablation.json is skipped, so if the
# GPU job expires midway, resubmit it, re-open the tunnel, and run this again.
#
#   .\scripts\run_final_eval.ps1 -Model llama3.1:8b -NumCtx 24576 -OllamaHost http://localhost:11436
#
# Datasets are produced by tools/prepare_real_app.py (<name>_ds + <name>_ds_libs.txt).
param(
    [string]$Model = "llama3.1:8b",
    [int]$NumCtx = 24576,
    [int]$Repeats = 3,
    [int]$MaxClasses = 25,
    [string]$OllamaHost = "http://localhost:11436",
    [string]$DataDir = "$env:TEMP",
    [string]$OutDir = "$env:TEMP\final_eval",
    [string[]]$Apps = @("markor", "aegis", "catima", "todo", "fnotes"),
    # Skip in-run compile checks (GPU time only); compute recompilability later
    # from the saved renames with tools/recompile_from_renames.py.
    [switch]$NoRecompile
)

$Apps = $Apps | ForEach-Object { $_ -split "," } | Where-Object { $_ }   # accept "a,b,c" too
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
$env:OLLAMA_HOST = $OllamaHost
$repo = Split-Path -Parent $PSScriptRoot
$androidJar = "$env:LOCALAPPDATA\Android\Sdk\platforms\android-36\android.jar"
$tag = ($Model -replace '[:.]', '_')
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

foreach ($app in $Apps) {
    $ds = Join-Path $DataDir "${app}_ds"
    $libs = Join-Path $DataDir "${app}_ds_libs.txt"
    if ($app -eq "todo" -and -not (Test-Path $libs)) { $libs = Join-Path $DataDir "todo_classpath.txt" }
    $out = Join-Path $OutDir "${app}__$tag"
    if (Test-Path (Join-Path $out "ablation.json")) { Write-Output "== ${app}: already done, skipping"; continue }
    if (-not (Test-Path (Join-Path $ds "classes.dex"))) { Write-Output "== ${app}: no dataset at $ds, skipping"; continue }

    Write-Output "== $app ($Model, num_ctx=$NumCtx, repeats=$Repeats) started $(Get-Date -Format HH:mm)"
    $started = Get-Date
    & python -u (Join-Path $repo "tools\run_ablation.py") `
        --dex (Join-Path $ds "classes.dex") --mapping (Join-Path $ds "mapping.txt") `
        --out $out --model $Model --num-ctx $NumCtx --repeats $Repeats --max-classes $MaxClasses `
        $(if ($NoRecompile) { "--no-recompile" } else { @("--classpath", "$androidJar;@$libs", "--verify-compile") }) *>&1 |
        ForEach-Object { "$_" } | Select-String -Pattern "^\[ablation\] B\d(_r\d)?: \{|Error|Traceback"
    Write-Output ("== $app finished in {0:N0} min" -f ((Get-Date) - $started).TotalMinutes)
}
Write-Output "All done. Per-app results: $OutDir\<app>__$tag\ablation.md"
