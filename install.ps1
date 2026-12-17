# ck-adlc: instalacja na Windows (PowerShell 5.1+). Na Linux i macOS użyj install.sh.
# Źródło pakietu: parametr -Source albo zmienna CK_SOURCE (repo git z tagiem, indeks, ścieżka lokalna).
param(
    [string]$Source = $(if ($env:CK_SOURCE) { $env:CK_SOURCE } else { "git+https://github.com/dbqm45/ck-adlc" })
)
$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    Write-Error "To nie jest Windows. Uruchom install.sh."
    exit 2
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Instaluję uv (menedżer pakietów Pythona; sam pobierze Pythona, jeśli go brak)..."
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "Instaluję ck-adlc (windows) z: $Source"
uv tool install --force --python ">=3.10" $Source
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv tool update-shell *> $null

ck --version
Write-Host "Gotowe. W repozytorium projektu uruchom: ck install"
