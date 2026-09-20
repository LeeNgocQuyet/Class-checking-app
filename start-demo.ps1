param([switch]$Production)
$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$pythonPath = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run setup.ps1 first.' }
foreach ($port in @(8000,3000)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) { throw "Port $port is already in use. Stop the existing demo process first." }
}
$backendDir = Join-Path $projectDir 'backend'
$frontendDir = Join-Path $projectDir 'frontend'
if (-not (Test-Path -LiteralPath (Join-Path $backendDir '.env'))) { Copy-Item -LiteralPath (Join-Path $backendDir '.env.example') -Destination (Join-Path $backendDir '.env') }
$backend = Start-Process -FilePath $pythonPath -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory $backendDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectDir 'backend.stdout.log') -RedirectStandardError (Join-Path $projectDir 'backend.stderr.log')
$worker = $null
try {
    $worker = Start-Process -FilePath $pythonPath -ArgumentList '-m','app.worker' -WorkingDirectory $backendDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectDir 'worker.stdout.log') -RedirectStandardError (Join-Path $projectDir 'worker.stderr.log')
    Set-Location -LiteralPath $frontendDir
    Write-Host 'LectureFlow: http://127.0.0.1:3000 | API docs: http://127.0.0.1:8000/docs'
    Write-Host 'Press Ctrl+C to stop. Logs: backend.stderr.log and worker.stderr.log'
    if ($Production) { npm.cmd run start } else { npm.cmd run dev }
} finally {
    if ($null -ne $worker -and -not $worker.HasExited) { $worker.Kill($true) }
    if (-not $backend.HasExited) { $backend.Kill() }
    Set-Location -LiteralPath $projectDir
}
