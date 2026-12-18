# ck-adlc: instalacja na Windows (PowerShell 5.1+). Na Linux i macOS użyj install.sh.
# Źródło pakietu: parametr -Source albo zmienna CK_SOURCE (repo git z tagiem, indeks, ścieżka lokalna).
# Bez nich: najnowsze wydanie vX.Y.Z z repo (bez wydania albo bez gita: gałąź główna).
param(
    [string]$Source = $env:CK_SOURCE
)
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/dbqm45/ck-adlc"
if (-not $Source) {
    $Source = "git+$Repo"
    if (Get-Command git -ErrorAction SilentlyContinue) {
        # PowerShell 5.1 przy "Stop" traktuje stderr gita jako błąd: tu brak odpowiedzi to tylko brak wydania
        $ErrorActionPreference = "Continue"
        try {
            $tags = git ls-remote --tags --refs $Repo "v*" 2>$null | ForEach-Object { ($_ -split "refs/tags/")[-1] } |
                Where-Object { $_ -match '^v\d+\.\d+\.\d+$' } | Sort-Object { [version]$_.Substring(1) }
            if ($tags) { $Source = "git+$Repo@" + @($tags)[-1] }
        } catch { }
        $ErrorActionPreference = "Stop"
    }
}
if ($env:CK_INSTALL_PRINT_SOURCE -eq "1") { Write-Output $Source; exit 0 }   # test CI: samo źródło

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
