#!/bin/bash
# Start OpenCode on a client Pi. Each run gets its own session database in tmpfs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$SCRIPT_DIR/opencode-guard.sh" ]]; then
  # shellcheck source=opencode-guard.sh
  source "$SCRIPT_DIR/opencode-guard.sh"
else
  # shellcheck source=/usr/local/lib/opencode/opencode-guard.sh
  source /usr/local/lib/opencode/opencode-guard.sh
fi

INSIDE=0
if [[ "${1:-}" == "--inside" ]]; then
  INSIDE=1
  shift
fi

NAME="${PI_CLUSTER_HOSTNAME:-$(hostname -s)}"
BLOCK="$(opencode_run_block "$NAME")"
if [[ -n "$BLOCK" ]]; then
  printf '%s\n' "$BLOCK" >&2
  exit 1
fi

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run OpenCode as jason, not root." >&2
  exit 1
fi

if [[ "$INSIDE" -eq 0 && "${OPENCODE_NO_SCOPE:-}" != 1 ]]; then
  MEM="$(opencode_memory_max "$NAME")"
  if command -v systemd-run >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
    exec systemd-run --scope --quiet --collect \
      -p "MemoryMax=${MEM}" \
      -p MemorySwapMax=0 \
      -p CPUQuota=50% \
      "$0" --inside "$@"
  fi
  KB="$(python3 -c 'import sys; print(int(sys.argv[1].rstrip("M")) * 1024)' "$MEM")"
  ulimit -v "$KB" || true
fi

if [[ -z "${NVIDIA_API_KEY:-}" && -f /etc/orbit/nim.key ]]; then
  if ! python3 -c 'import os, sys; raise SystemExit(0 if os.stat(sys.argv[1]).st_mode & 0o077 == 0 else 1)' /etc/orbit/nim.key; then
    echo "Refusing /etc/orbit/nim.key because it is readable by group or others." >&2
    exit 1
  fi
  NVIDIA_API_KEY="$(python3 -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).read_text().strip())' /etc/orbit/nim.key)"
  export NVIDIA_API_KEY
fi

REPO_CONFIG=""
if [[ -f "$SCRIPT_DIR/../opencode/opencode.json" ]]; then
  REPO_CONFIG="$(cd "$SCRIPT_DIR/.." && pwd)/opencode/opencode.json"
fi
if [[ -z "${OPENCODE_CONFIG:-}" ]]; then
  if [[ -f /etc/opencode/opencode.json ]]; then
    export OPENCODE_CONFIG=/etc/opencode/opencode.json
  elif [[ -n "$REPO_CONFIG" ]]; then
    export OPENCODE_CONFIG="$REPO_CONFIG"
  fi
fi

BASE="/run/opencode/${USER}"
if [[ ! -w /run/opencode ]]; then
  BASE="${TMPDIR:-/tmp}/opencode-${USER}"
fi
opencode_choose_data "$BASE"
export XDG_DATA_HOME="${OPENCODE_DATA_DIR}/share"
export XDG_STATE_HOME="${OPENCODE_DATA_DIR}/state"

REAL="${OPENCODE_BIN:-}"
if [[ -z "$REAL" ]]; then
  for candidate in /usr/local/lib/opencode/opencode-real "${HOME}/.opencode/bin/opencode" /home/jason/.opencode/bin/opencode; do
    if [[ -x "$candidate" && "$candidate" != "$0" ]]; then
      REAL="$candidate"
      break
    fi
  done
fi
if [[ ! -x "${REAL:-}" ]]; then
  echo "The OpenCode binary is not installed on this board yet. Run: sudo bash scripts/install-opencode.sh" >&2
  exit 1
fi
exec "$REAL" "$@"
