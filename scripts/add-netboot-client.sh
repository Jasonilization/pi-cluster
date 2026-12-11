#!/bin/bash
# Clone pi-nas into a per-board NFS root and TFTP dir.
# Usage: sudo ./add-netboot-client.sh pi-sdr a1b2c3d4
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo $0 <hostname> <serial8>" >&2
  exit 1
fi

NAME="${1:?hostname e.g. pi-sdr}"
SERIAL="${2:?last 8 hex digits of serial}"
SERIAL="$(echo "$SERIAL" | tr 'A-F' 'a-f')"
NAS_IP="$(cat /etc/pi-cluster-nas-ip 2>/dev/null || true)"
if [[ -z "$NAS_IP" ]]; then
  NAS_IP="$(ip -4 -o addr show eth0 | awk '{print $4}' | cut -d/ -f1)"
fi

ROOT="/nfs/${NAME}"
TFTP="/tftpboot/${SERIAL}"

if [[ -e "$ROOT" ]]; then
  echo "$ROOT already exists; refusing to overwrite" >&2
  exit 1
fi

if [[ -f /etc/pi-cluster-roles-installed || -f /etc/systemd/system/orbit-dispatch.service || -d /etc/pihole || -d /opt/AdGuardHome || -x /usr/local/bin/opencode-pi ]]; then
  if [[ "${PI_CLUSTER_CLONE_ANYWAY:-}" != 1 ]]; then
    echo "This disk already has role packages. Clone the clients before Samba, Orbit, Pi-hole, or AdGuard, or the new root inherits them." >&2
    echo "Override with PI_CLUSTER_CLONE_ANYWAY=1." >&2
    exit 1
  fi
fi

mkdir -p "$ROOT" "$TFTP"

echo "Copying OS to $ROOT (slow on the spinning disk)..."
rsync -xa --info=progress2 \
  --exclude /nfs --exclude /tftpboot --exclude /srv \
  --exclude /proc --exclude /sys --exclude /dev \
  --exclude /run --exclude /tmp --exclude /mnt --exclude /media \
  --exclude /boot/firmware \
  / "$ROOT/"

mkdir -p "$ROOT/boot/firmware"
cp -a /boot/firmware/. "$TFTP/"
cp -a /boot/firmware/. "$ROOT/boot/firmware/"

echo "$NAME" >"$ROOT/etc/hostname"
if grep -q '^127.0.1.1' "$ROOT/etc/hosts"; then
  sed -i "s/^127.0.1.1.*/127.0.1.1\t${NAME}/" "$ROOT/etc/hosts"
else
  echo -e "127.0.1.1\t${NAME}" >>"$ROOT/etc/hosts"
fi

: >"$ROOT/etc/machine-id"
rm -f "$ROOT/etc/ssh/ssh_host_"*

chroot "$ROOT" /usr/bin/ssh-keygen -A

# Client must not start a second PXE server
chroot "$ROOT" /bin/systemctl disable dnsmasq nfs-kernel-server 2>/dev/null || true
chroot "$ROOT" /bin/systemctl mask dnsmasq nfs-kernel-server 2>/dev/null || true

# fstab: drop PARTUUID root/boot, mount firmware over NFS
python3 - <<PY
from pathlib import Path
p = Path("$ROOT/etc/fstab")
lines = []
for line in p.read_text().splitlines():
    s = line.strip()
    if not s or s.startswith("#"):
        lines.append(line)
        continue
    if "proc" in s.split()[0] or s.split()[1] == "/proc":
        lines.append(line)
        continue
    if "PARTUUID" in s or s.startswith("/dev/mmcblk") or s.startswith("/dev/sda"):
        continue
    lines.append(line)
lines.append("${NAS_IP}:${TFTP} /boot/firmware nfs defaults,vers=3 0 0")
p.write_text("\n".join(lines) + "\n")
PY

CMDLINE="$TFTP/cmdline.txt"
python3 - <<PY
from pathlib import Path
p = Path("$CMDLINE")
parts = p.read_text().split()
kept = [x for x in parts if not x.startswith("root=") and not x.startswith("nfsroot=")
        and not x.startswith("init=") and x != "rootwait"]
kept += [
    "root=/dev/nfs",
    "nfsroot=${NAS_IP}:${ROOT},vers=3",
    "rw",
    "ip=dhcp",
    "rootwait",
]
p.write_text(" ".join(kept) + "\n")
PY

NET="$(echo "$NAS_IP" | awk -F. '{printf "%s.%s.%s.0", $1,$2,$3}')"
EXPORT="/nfs/${NAME} ${NET}/24(rw,sync,no_subtree_check,no_root_squash)"
if ! grep -q "^/nfs/${NAME} " /etc/exports 2>/dev/null; then
  echo "$EXPORT" >> /etc/exports
fi
exportfs -ra
systemctl restart dnsmasq

echo "Client ${NAME} serial ${SERIAL}"
echo "  NFS  ${NAS_IP}:${ROOT}"
echo "  TFTP ${TFTP}"
echo "Boot that Pi with Ethernet, no SD, no USB disk."
