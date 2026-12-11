#!/bin/bash
# One command after a board is up. Clone every client before running this on alpha.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo bash $0" >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
NAME="$(hostname -s)"

case "$NAME" in
  pi-alpha|pi-nas)
    if [[ ! -d /nfs/pi-beta && "${PI_CLUSTER_INSTALL_ANYWAY:-}" != 1 ]]; then
      echo "Clone pi-beta, pi-gamma, pi-delta, pi-epsilon, and pi-zeta before installing roles on alpha." >&2
      echo "A later clone copies whatever is on this disk. Override with PI_CLUSTER_INSTALL_ANYWAY=1." >&2
      exit 1
    fi
    bash "$SOURCE/scripts/install-samba.sh"
    bash "$SOURCE/scripts/orbit-install.sh" --install-packages
    ;;
  pi-beta|pi-gamma|pi-delta)
    bash "$SOURCE/scripts/orbit-install.sh" --install-packages
    bash "$SOURCE/scripts/install-opencode.sh"
    ;;
  pi-epsilon)
    bash "$SOURCE/scripts/install-pihole.sh"
    bash "$SOURCE/scripts/install-opencode.sh"
    ;;
  pi-zeta)
    bash "$SOURCE/scripts/orbit-install.sh" --install-packages
    bash "$SOURCE/scripts/install-adguard.sh"
    bash "$SOURCE/scripts/install-opencode.sh"
    ;;
  *)
    echo "This host is ${NAME}. Run this on pi-alpha through pi-zeta after that board is up." >&2
    exit 1
    ;;
esac

date -u +%Y-%m-%dT%H:%M:%SZ >/etc/pi-cluster-roles-installed
echo "Role install finished on ${NAME}."
