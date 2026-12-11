#!/bin/bash
# Shared rules for OpenCode on the cluster. Sourced, not executed.

opencode_install_block() {
  case "$1" in
    pi-alpha|pi-nas)
      printf '%s\n' "OpenCode stays off ${1}. This board serves every netboot root, so an agent here can stall all five clients."
      ;;
    pi-beta|pi-gamma|pi-delta|pi-epsilon|pi-zeta) ;;
    *)
      printf '%s\n' "OpenCode installs on the client Pis after they netboot. This host is ${1}."
      ;;
  esac
}

opencode_memory_max() {
  case "$1" in
    pi-epsilon) printf '%s\n' 384M ;;
    pi-beta|pi-zeta) printf '%s\n' 512M ;;
    *) printf '%s\n' 640M ;;
  esac
}

opencode_run_block() {
  local host="$1"
  local install_block
  install_block="$(opencode_install_block "$host")"
  if [[ -n "$install_block" ]]; then
    printf '%s\n' "$install_block"
    return 0
  fi
  if [[ "$host" == "pi-beta" ]] && command -v pgrep >/dev/null 2>&1 && pgrep -x satdump >/dev/null 2>&1; then
    printf '%s\n' "SatDump is running on pi-beta. OpenCode waits until that pass finishes."
  fi
}

# Sets OPENCODE_DATA_DIR. Holds flock fd 9 on the main dir so a second
# process on this board gets its own database instead of deadlocking.
opencode_choose_data() {
  local base="$1"
  mkdir -p "$base"
  if command -v flock >/dev/null 2>&1; then
    exec 9>>"$base/main.lock"
    if flock -n 9; then
      OPENCODE_DATA_DIR="$base/main"
    else
      OPENCODE_DATA_DIR="$base/run-$$"
    fi
  else
    OPENCODE_DATA_DIR="$base/run-$$"
  fi
  mkdir -p "$OPENCODE_DATA_DIR/share/opencode" "$OPENCODE_DATA_DIR/state"
}
