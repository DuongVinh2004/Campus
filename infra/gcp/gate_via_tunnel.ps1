# Run the RAG regression gate against the cloud server through an IAP SSH tunnel to its loopback API.
#
#   powershell -ExecutionPolicy Bypass -File infra/gcp/gate_via_tunnel.ps1             # quick gate
#   powershell -ExecutionPolicy Bypass -File infra/gcp/gate_via_tunnel.ps1 -Suites safety,core
#   powershell -ExecutionPolicy Bypass -File infra/gcp/gate_via_tunnel.ps1 -CheckOnly  # tunnel + readiness only, no sign-in
#
# Why a tunnel: the password sign-in (/v1/knowledge/platform/session) accepts only loopback clients by design (audit
# 2026-11-25, H1), so the gate signed in over https://<domain> gets 403. Through the tunnel the API sees 127.0.0.1, exactly
# like a test run on the server itself; nothing on the server is relaxed. The gate signs in with the synthetic student
# account in infra/local/knowledge-platform-20261023/student-credentials.json (the same account exists on the server).
param(
    [string]$Suites = "",
    [switch]$CheckOnly,
    [int]$LocalPort = 18015,
    [string]$Instance = "campus247-server",
    [string]$Zone = "asia-southeast1-b",
    [string]$Project = "campus-516213"
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$base = "http://127.0.0.1:$LocalPort"

$gcloud = (Get-Command gcloud.cmd -ErrorAction SilentlyContinue).Source
if (-not $gcloud) { $gcloud = (Get-Command gcloud).Source }
$forward = "${LocalPort}:127.0.0.1:8015"
$tunnel = Start-Process -FilePath $gcloud -PassThru -WindowStyle Hidden -ArgumentList @(
    "compute", "ssh", $Instance, "--zone", $Zone, "--project", $Project, "--tunnel-through-iap", "--", "-L", $forward, "-N")
try {
    $ready = $false
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 2
        try {
            $r = Invoke-RestMethod -Uri "$base/health/ready" -TimeoutSec 5
            if ($r.status -eq "ready") { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) { throw "Tunnel to $Instance did not answer $base/health/ready within 90 s" }
    Write-Host "Tunnel open: $base -> $Instance 127.0.0.1:8015 (status ready, release generation $($r.rag_v2.generation))"
    if ($CheckOnly) { return }
    $gateArgs = @("evals/runners/rag_regression_gate.py", "run", "--base-url", $base)
    if ($Suites) { $gateArgs += @("--suites", $Suites) } else { $gateArgs += "--quick" }
    Push-Location $root
    try { & python @gateArgs; $code = $LASTEXITCODE } finally { Pop-Location }
    Write-Host "gate exit code $code"
} finally {
    # gcloud starts plink as a child process: end the whole tree so the local port is freed.
    & taskkill.exe /PID $tunnel.Id /T /F 2>$null | Out-Null
}
