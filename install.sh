#!/bin/sh
# ck-adlc: instalacja na Linux i macOS. Na Windows użyj install.ps1.
# Źródło pakietu: pierwszy argument albo CK_SOURCE (repo git z tagiem, indeks, ścieżka lokalna).
# Bez nich: najnowsze wydanie vX.Y.Z z repo (bez wydania albo bez gita: gałąź główna).
set -eu

REPO="https://github.com/dbqm45/ck-adlc"
SOURCE="${1:-${CK_SOURCE:-}}"
if [ -z "$SOURCE" ]; then
  TAG=$(git ls-remote --tags --refs "$REPO" 'v*' 2>/dev/null | sed 's#.*refs/tags/##' \
        | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1 || true)
  SOURCE="git+$REPO${TAG:+@v$TAG}"
fi
if [ "${CK_INSTALL_PRINT_SOURCE:-}" = 1 ]; then echo "$SOURCE"; exit 0; fi   # test CI: samo źródło

case "$(uname -s)" in
  Linux)  OS=linux ;;
  Darwin) OS=macos ;;
  MINGW*|MSYS*|CYGWIN*)
    echo "To jest Windows. Uruchom w PowerShell: irm <adres>/install.ps1 | iex" >&2
    exit 2 ;;
  *) echo "Nieobsługiwany system: $(uname -s)" >&2; exit 2 ;;
esac

if ! command -v uv >/dev/null 2>&1; then
  echo "Instaluję uv (menedżer pakietów Pythona; sam pobierze Pythona, jeśli go brak)..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    wget -qO- https://astral.sh/uv/install.sh | sh
  fi
  PATH="$HOME/.local/bin:$PATH"
  export PATH
fi

echo "Instaluję ck-adlc ($OS) z: $SOURCE"
uv tool install --force --python ">=3.10" "$SOURCE"
uv tool update-shell >/dev/null 2>&1 || true

ck --version
echo "Gotowe. W repozytorium projektu uruchom: ck install"
