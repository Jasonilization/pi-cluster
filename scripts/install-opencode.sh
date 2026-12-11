#!/bin/bash
# Install the guarded OpenCode launcher on a client Pi. It does not start at boot.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo bash $0" >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=opencode-guard.sh
source "$SOURCE/scripts/opencode-guard.sh"
NAME="$(hostname -s)"
BLOCK="$(opencode_install_block "$NAME")"
if [[ -n "$BLOCK" ]]; then
  printf '%s\n' "$BLOCK" >&2
  exit 1
fi

install -d -m 755 /etc/opencode /usr/local/lib/opencode /usr/local/bin
install -m 644 "$SOURCE/opencode/opencode.json" /etc/opencode/opencode.json
install -m 755 "$SOURCE/scripts/opencode-guard.sh" /usr/local/lib/opencode/opencode-guard.sh
install -m 755 "$SOURCE/scripts/opencode-pi.sh" /usr/local/bin/opencode-pi
install -m 755 "$SOURCE/scripts/opencode-pi.sh" /usr/local/bin/opencode
printf '%s\n' 'd /run/opencode 0755 jason jason -' >/etc/tmpfiles.d/opencode.conf
systemd-tmpfiles --create /etc/tmpfiles.d/opencode.conf || install -d -o jason -g jason /run/opencode
printf '%s\n' 'export PATH="/usr/local/bin:${PATH}"' >/etc/profile.d/opencode-pi.sh

if [[ ! -x /home/jason/.opencode/bin/opencode ]]; then
  apt-get update
  apt-get install -y curl ca-certificates
  sudo -u jason -H bash -c 'curl -fsSL https://opencode.ai/install | bash'
fi
if [[ -x /home/jason/.opencode/bin/opencode ]]; then
  ln -sfn /home/jason/.opencode/bin/opencode /usr/local/lib/opencode/opencode-real
fi
if [[ -f /home/jason/.bashrc ]] && grep -q '\.opencode/bin' /home/jason/.bashrc; then
  sed -i 's|^.*\.opencode/bin.*$|# Use /usr/local/bin/opencode so the cluster guard stays in front.|' /home/jason/.bashrc
fi

echo "OpenCode is installed on ${NAME}. Start it as jason: opencode"
echo "A second session on this board gets its own database, so the two do not deadlock."
echo "It is not a boot service. pi-alpha does not get a copy."
