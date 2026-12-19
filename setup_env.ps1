# FraudWatch - create the Python environment (Windows PowerShell)
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File .\setup_env.ps1
#
# The virtual environment is created OUTSIDE OneDrive (in %USERPROFILE%\.venvs\fraudwatch)
# because OneDrive would otherwise sync thousands of library files (several hundred MB).
# Each group member runs this script once on their own computer.

$ErrorActionPreference = "Stop"
$venv = Join-Path $env:USERPROFILE ".venvs\fraudwatch"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path $venv)) {
    Write-Host "Creating virtual environment in $venv"
    python -m venv $venv
}
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip
if (Test-Path (Join-Path $projectRoot "requirements.txt")) {
    Write-Host "Installing pinned versions from requirements.txt"
    & $py -m pip install -r (Join-Path $projectRoot "requirements.txt")
} else {
    Write-Host "Installing libraries from requirements-in.txt (first setup)"
    & $py -m pip install -r (Join-Path $projectRoot "requirements-in.txt")
    & $py -m pip freeze | Out-File -Encoding utf8 (Join-Path $projectRoot "requirements.txt")
}
& $py -c "import pandas, numpy, pyarrow, faker, duckdb, sklearn, plotly; print('Environment OK')"
Write-Host ""
Write-Host "Activate it with:  & `"$venv\Scripts\Activate.ps1`""
