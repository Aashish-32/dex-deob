# Orchestrate the final evaluation across several Unity GPU jobs.
#
# For each (job id -> local port -> apps) entry: wait until the job's Ollama
# server prints READY, open an SSH tunnel to it, then run run_final_eval.ps1 for
# that job's apps. Jobs start at different times; each group begins as soon as
# its GPU is ready. Logs: <OutDir>\<group>.log, tunnels: <OutDir>\tunnel_<port>.log
#
#   .\scripts\launch_final_eval.ps1 -Jobs @{ "65423440"="11441:markor"; "65423441"="11442:aegis"; "65423442"="11443:catima,fnotes,todo" }
param(
    [Parameter(Mandatory)] [hashtable]$Jobs,
    [string]$Model = "qwen2.5-coder:32b",
    [int]$NumCtx = 32768,
    [string]$OutDir = "$env:TEMP\final_eval",
    [string]$RemoteDir = "~/dex_deob_unity",
    [switch]$NoRecompile    # passed through to run_final_eval.ps1
)

$repo = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$pending = @{} + $Jobs

while ($pending.Count -gt 0) {
    foreach ($job in @($pending.Keys)) {
        $port, $apps = $pending[$job] -split ":", 2
        $line = ssh -o BatchMode=yes -o ConnectTimeout=20 unity "grep -h 'READY NODE=' $RemoteDir/*-$job.out 2>/dev/null; squeue -h -j $job -o %T 2>/dev/null"
        $ready = $line | Select-String -Pattern "READY NODE=(\S+) PORT=(\d+)"
        if ($ready) {
            $node, $rport = $ready.Matches[0].Groups[1].Value, $ready.Matches[0].Groups[2].Value
            Write-Output "$(Get-Date -Format HH:mm) job $job ready on ${node}:$rport -> localhost:$port, apps: $apps"
            Start-Process -WindowStyle Hidden ssh -ArgumentList @("-o","BatchMode=yes","-o","ServerAliveInterval=30","-o","ExitOnForwardFailure=yes","-N","-L","${port}:${node}:$rport","unity") `
                -RedirectStandardError (Join-Path $OutDir "tunnel_$port.log")
            Start-Sleep -Seconds 8
            $group = ($apps -replace ",", "_")
            $runArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $repo "scripts\run_final_eval.ps1"),
                "-Model", $Model, "-NumCtx", $NumCtx, "-OllamaHost", "http://localhost:$port",
                "-OutDir", $OutDir, "-Apps", $apps)
            if ($NoRecompile) { $runArgs += "-NoRecompile" }
            Start-Process -WindowStyle Hidden powershell -ArgumentList $runArgs `
                -RedirectStandardOutput (Join-Path $OutDir "$group.log") -RedirectStandardError (Join-Path $OutDir "$group.err")
            $pending.Remove($job)
        } elseif (-not ($line | Where-Object { $_ -match "PENDING|RUNNING|CONFIGURING" })) {
            Write-Output "$(Get-Date -Format HH:mm) job $job is no longer queued or running and never became READY; dropping"
            $pending.Remove($job)
        }
    }
    if ($pending.Count -gt 0) { Start-Sleep -Seconds 30 }
}
Write-Output "$(Get-Date -Format HH:mm) all groups launched; follow $OutDir\*.log"
