#!/bin/bash
# AdGuard Home on pi-zeta only. DNS on 53, web UI on 3000, DHCP off.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo bash $0" >&2
  exit 1
fi

NAME="$(hostname -s)"
if [[ "$NAME" != "pi-zeta" ]]; then
  echo "AdGuard Home is installed only on pi-zeta. pi-epsilon already uses port 53 for Pi-hole." >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=cluster-password.sh
source "$SOURCE/scripts/cluster-password.sh"
if ! PASS="$(cluster_web_password "${PI_CLUSTER_PASSWORD_FILE:-$SOURCE/var/secrets/cluster.password}")"; then
  echo "Create a private mode-0600 var/secrets/cluster.password file or set PI_WEB_PASSWORD, then run this again." >&2
  exit 1
fi

PKG_URL="https://static.adtidy.org/adguardhome/release/AdGuardHome_linux_arm64.tar.gz"
if [[ ! -x /opt/AdGuardHome/AdGuardHome ]]; then
  tmp="$(mktemp -d)"
  curl -fL --retry 3 -o "$tmp/AdGuardHome.tar.gz" "$PKG_URL"
  tar -C /opt -xzf "$tmp/AdGuardHome.tar.gz"
  rm -rf "$tmp"
fi

if [[ ! -f /opt/AdGuardHome/AdGuardHome.yaml ]]; then
  apt-get update
  apt-get install -y apache2-utils
  HASH="$(htpasswd -bnBC 10 "" "$PASS" | tr -d ':\n' | sed 's/\$2y/\$2a/')"
  sed "s|__BCRYPT__|${HASH}|" "$SOURCE/adguard/AdGuardHome.yaml" >/opt/AdGuardHome/AdGuardHome.yaml
  chmod 600 /opt/AdGuardHome/AdGuardHome.yaml
  unset HASH
fi
unset PASS

if [[ ! -f /etc/systemd/system/AdGuardHome.service && ! -f /lib/systemd/system/AdGuardHome.service ]]; then
  (cd /opt/AdGuardHome && ./AdGuardHome --no-check-update -s install)
else
  (cd /opt/AdGuardHome && ./AdGuardHome --no-check-update -s restart) || systemctl restart AdGuardHome
fi

IP="$(ip -4 -o addr show dev eth0 | awk '{print $4; exit}' | cut -d/ -f1)"
echo "AdGuard Home DNS is on ${IP:-this board}, port 53. The web UI is http://${IP:-pi-zeta}:3000"
echo "Login is jason, same password as SSH. DHCP is off."
echo "The router should keep using pi-epsilon for DNS. Use this address only if you later want AdGuard instead."
