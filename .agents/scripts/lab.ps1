# Windows wrapper for lab.sh: finds Git Bash and forwards every argument.
# Usage: powershell -NoProfile -File .agents/scripts/lab.ps1 local 03
$ErrorActionPreference = "Stop"

$candidates = @(
    "C:\Program Files\Git\bin\bash.exe",
    "C:\Program Files (x86)\Git\bin\bash.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Git\bin\bash.exe")
)

$bash = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $bash) {
    Write-Error "Git Bash not found. Install Git for Windows or run lab.sh from a bash shell."
    exit 1
}

& $bash (Join-Path $PSScriptRoot "lab.sh") @args
exit $LASTEXITCODE
