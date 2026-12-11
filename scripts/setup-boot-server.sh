#!/bin/bash
# Run on pi-nas after its IP is reserved on the router.
# Proxy DHCP + TFTP + NFS. Does not replace the home router DHCP/DNS.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo $0" >&2
  exit 1
fi

IFACE="${IFACE:-eth0}"
eval "$(ip -4 -o addr show dev "$IFACE" | awk '{print $4}' | awk -F/ '{
  split($1, a, ".")
  printf "NAS_IP=%s\nPREFIX=%s\nBCAST=%s.%s.%s.255\nNET=%s.%s.%s.0\n", $1, $2, a[1], a[2], a[3], a[1], a[2], a[3]
}')"

if [[ -z "${NAS_IP:-}" ]]; then
  echo "No IPv4 on $IFACE" >&2
  exit 1
fi

echo "Using NAS_IP=$NAS_IP  BCAST=$BCAST  NET=$NET/$PREFIX"

apt-get update
apt-get -y install dnsmasq nfs-kernel-server rsync tcpdump ethtool

mkdir -p /tftpboot /nfs /srv/nas
chmod 777 /tftpboot
chown jason:jason /srv/nas 2>/dev/null || true

cat >/etc/dnsmasq.d/pi-netboot.conf <<EOF
# Home router keeps DHCP and DNS. This only answers PXE/TFTP for Raspberry Pi.
port=0
dhcp-range=${BCAST},proxy
log-dhcp
enable-tftp
tftp-root=/tftpboot
pxe-service=0,"Raspberry Pi Boot"
interface=${IFACE}
bind-interfaces
EOF

# Stop the packaged default from fighting us
if [[ -f /etc/dnsmasq.conf ]]; then
  if ! grep -q 'conf-dir=/etc/dnsmasq.d' /etc/dnsmasq.conf; then
    echo 'conf-dir=/etc/dnsmasq.d' >> /etc/dnsmasq.conf
  fi
fi

EXPORTS_LINE_TFTP="/tftpboot ${NET}/${PREFIX}(rw,sync,no_subtree_check,no_root_squash)"
if ! grep -q '^/tftpboot ' /etc/exports 2>/dev/null; then
  echo "$EXPORTS_LINE_TFTP" >> /etc/exports
fi

systemctl enable --now rpcbind nfs-kernel-server dnsmasq
exportfs -ra
systemctl restart dnsmasq nfs-kernel-server

echo "$NAS_IP" >/etc/pi-cluster-nas-ip
echo "Boot server up. NAS_IP saved to /etc/pi-cluster-nas-ip"
echo "Next: scripts/add-netboot-client.sh <name> <serial8>"
