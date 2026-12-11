#!/bin/bash
# Pi-hole v6 on pi-epsilon only. The router remains the DHCP server.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo bash $0" >&2
  exit 1
fi

NAME="$(hostname -s)"
if [[ "$NAME" != "pi-epsilon" ]]; then
  echo "Pi-hole is installed only on pi-epsilon. It needs port 53, which alpha's dnsmasq must not use and which AdGuard Home uses on pi-zeta." >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=cluster-password.sh
source "$SOURCE/scripts/cluster-password.sh"
if ! PASS="$(cluster_web_password "${PI_CLUSTER_PASSWORD_FILE:-$SOURCE/var/secrets/cluster.password}")"; then
  echo "Create a private mode-0600 var/secrets/cluster.password file or set PI_WEB_PASSWORD, then run this again." >&2
  exit 1
fi

CIDR="$(ip -4 -o addr show dev eth0 | awk '{print $4; exit}')"
if [[ -z "$CIDR" ]]; then
  echo "eth0 has no IPv4 address. Plug in Ethernet and try again." >&2
  exit 1
fi

install -d -m 755 /etc/pihole
grep '^https://' "$SOURCE/pihole/adlists.list" >/etc/pihole/adlists.list
chmod 644 /etc/pihole/adlists.list

if [[ ! -f /etc/pihole/pihole.toml && ! -f /etc/pihole/setupVars.conf ]]; then
  cat >/etc/pihole/setupVars.conf <<EOF
PIHOLE_INTERFACE=eth0
IPV4_ADDRESS=${CIDR}
PIHOLE_DNS_1=1.1.1.1
PIHOLE_DNS_2=1.0.0.1
PIHOLE_DNS_3=9.9.9.9
QUERY_LOGGING=true
INSTALL_WEB_SERVER=true
INSTALL_WEB_INTERFACE=true
LIGHTTPD_ENABLED=false
CACHE_SIZE=10000
DNS_FQDN_REQUIRED=true
DNS_BOGUS_PRIV=true
DNSMASQ_LISTENING=single
DNSSEC=false
REV_SERVER=false
DHCP_ACTIVE=false
BLOCKING_ENABLED=true
PIHOLE_DOMAIN=lan
EOF
fi

export DEBIAN_FRONTEND=noninteractive
curl -fsSL https://install.pi-hole.net | bash /dev/stdin --unattended

chown pihole:pihole /etc/pihole/adlists.list 2>/dev/null || chmod 644 /etc/pihole/adlists.list

pihole-FTL --config dhcp.active false
pihole-FTL --config dns.interface eth0
pihole-FTL --config dns.listeningMode LOCAL
pihole-FTL --config dns.upstreams '[ "1.1.1.1", "1.0.0.1", "9.9.9.9" ]'
pihole-FTL --config webserver.port 80
pihole setpassword "$PASS" >/dev/null
unset PASS

pihole -g
systemctl restart pihole-FTL

IP="${CIDR%%/*}"
echo "Pi-hole is on ${IP}. Admin page: http://${IP}/admin"
echo "The admin password is the same one as SSH. There is no extra username."
echo "DHCP is off. On the router, set the LAN DNS server to ${IP} and leave the router as the DHCP server."
echo "Do not also point the router at pi-zeta. AdGuard Home there is the spare resolver."
