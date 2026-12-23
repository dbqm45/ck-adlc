#!/bin/sh
# ck-adlc: installation on Linux and macOS. On Windows use install.ps1.
# Package source: the first argument or CK_SOURCE (git repo with a tag, index, local path).
# Without them: the latest vX.Y.Z release from the repo (no release or no git: the main branch).
set -eu

REPO="https://github.com/dbqm45/ck-adlc"
SOURCE="${1:-${CK_SOURCE:-}}"
if [ -z "$SOURCE" ]; then
  TAG=$(git ls-remote --tags --refs "$REPO" 'v*' 2>/dev/null | sed 's#.*refs/tags/##' \
        | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1 || true)
  SOURCE="git+$REPO${TAG:+@v$TAG}"
fi
if [ "${CK_INSTALL_PRINT_SOURCE:-}" = 1 ]; then echo "$SOURCE"; exit 0; fi   # CI test: the source only

case "$(uname -s)" in
  Linux)  OS=linux ;;
  Darwin) OS=macos ;;
  MINGW*|MSYS*|CYGWIN*)
    echo "This is Windows. Run in PowerShell: irm <address>/install.ps1 | iex" >&2
    exit 2 ;;
  *) echo "Unsupported system: $(uname -s)" >&2; exit 2 ;;
esac

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (Python package manager; it downloads Python itself if missing)..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    wget -qO- https://astral.sh/uv/install.sh | sh
  fi
  PATH="$HOME/.local/bin:$PATH"
  export PATH
fi

echo "Installing ck-adlc ($OS) from: $SOURCE"
uv tool install --force --python ">=3.10" "$SOURCE"
uv tool update-shell >/dev/null 2>&1 || true

ck --version
echo "Done. In the project repository run: ck install"
