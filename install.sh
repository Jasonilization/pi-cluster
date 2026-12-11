#!/usr/bin/env bash
# ATLAS easy installer for macOS and Linux.
# Usage: ./install.sh [setup-wizard flags, e.g. --yes --port 8840]
set -euo pipefail
cd "$(dirname "$0")"

SKIP_BUILD=0
for arg in "$@"; do
  [ "$arg" = "--skip-build" ] && SKIP_BUILD=1
done

echo "==> ATLAS installer ($(uname -s 2>/dev/null || echo unknown OS))"

PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    version_ok="$("$candidate" -c 'import sys; print(1 if sys.version_info[:2] >= (3, 9) else 0)')"
    if [ "$version_ok" = "1" ]; then
      PYTHON="$candidate"
      break
    fi
  fi
done
if [ -z "$PYTHON" ]; then
  echo "error: Python 3.9+ not found. Install it from https://www.python.org/downloads/" >&2
  echo "  macOS:  brew install python   (or the python.org installer)" >&2
  echo "  Debian/Ubuntu: sudo apt install python3 python3-venv" >&2
  exit 1
fi
echo "    Python: $PYTHON ($("$PYTHON" --version))"

if [ ! -x ".venv/bin/python" ]; then
  echo "==> Creating virtual environment in .venv/"
  "$PYTHON" -m venv .venv
fi
echo "==> Installing Python packages"
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-atlas.txt

if [ "$SKIP_BUILD" = "0" ]; then
  if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo "error: Node.js/npm not found (needed to build the web UI)." >&2
    if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
      read -r -p "Install Node.js with Homebrew now? [y/N] " reply
      case "$reply" in y|Y|yes|YES) brew install node ;; *) echo "Re-run after: brew install node" >&2; exit 1 ;; esac
    elif command -v apt-get >/dev/null 2>&1; then
      read -r -p "Install Node.js with apt now? (distro Node may be old; see docs/INSTALL.md) [y/N] " reply
      case "$reply" in y|Y|yes|YES) sudo apt-get update && sudo apt-get install -y nodejs npm ;; *) echo "Re-run after installing Node >= 18." >&2; exit 1 ;; esac
    else
      echo "Install Node >= 18 from https://nodejs.org/ and re-run." >&2
      exit 1
    fi
  fi
  node_major="$(node --version | sed 's/^v//' | cut -d. -f1)"
  if [ "$node_major" -lt 18 ]; then
    echo "error: Node $(node --version) is too old (need >= 18). Upgrade Node.js and re-run." >&2
    exit 1
  fi
  echo "==> Building web UI (Node $(node --version))"
  if [ -f web/package-lock.json ]; then
    (cd web && npm ci)
  else
    (cd web && npm install)
  fi
  (cd web && npm run build)
fi

echo "==> Configuration wizard"
.venv/bin/python tools/atlas_setup.py --skip-deps "$@"
