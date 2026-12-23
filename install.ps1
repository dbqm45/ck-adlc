# ck-adlc: installation on Windows (PowerShell 5.1+). On Linux and macOS use install.sh.
# Package source: the -Source parameter or the CK_SOURCE variable (git repo with a tag, index, local path).
# Without them: the latest vX.Y.Z release from the repo (no release or no git: the main branch).
param(
    [string]$Source = $env:CK_SOURCE
)
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/dbqm45/ck-adlc"
if (-not $Source) {
    $Source = "git+$Repo"
    if (Get-Command git -ErrorAction SilentlyContinue) {
        # With "Stop", PowerShell 5.1 treats git stderr as an error: here no answer only means no release
        $ErrorActionPreference = "Continue"
        try {
            $tags = git ls-remote --tags --refs $Repo "v*" 2>$null | ForEach-Object { ($_ -split "refs/tags/")[-1] } |
                Where-Object { $_ -match '^v\d+\.\d+\.\d+$' } | Sort-Object { [version]$_.Substring(1) }
            if ($tags) { $Source = "git+$Repo@" + @($tags)[-1] }
        } catch { }
        $ErrorActionPreference = "Stop"
    }
}
if ($env:CK_INSTALL_PRINT_SOURCE -eq "1") { Write-Output $Source; exit 0 }   # CI test: the source only

if ($env:OS -ne "Windows_NT") {
    Write-Error "This is not Windows. Run install.sh."
    exit 2
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (Python package manager; it downloads Python itself if missing)..."
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "Installing ck-adlc (windows) from: $Source"
uv tool install --force --python ">=3.10" $Source
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv tool update-shell *> $null

ck --version
Write-Host "Done. In the project repository run: ck install"
