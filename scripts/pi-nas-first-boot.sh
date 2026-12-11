#!/bin/bash
# Run on pi-nas after the first USB boot. Sets USB-first boot order.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo $0" >&2
  exit 1
fi

apt-get update
apt-get -y full-upgrade
apt-get -y install raspi-config ethtool

# B2 NVMe/USB Boot -> BOOT_ORDER 0xf14 (USB then SD)
raspi-config nonint do_boot_order B2

echo "=== bootloader ==="
vcgencmd bootloader_config || true
echo "=== identity (write these into inventory.txt) ==="
echo -n "serial "; grep Serial /proc/cpuinfo | awk '{print substr($3, length($3)-7)}'
ethtool -P eth0 || true
hostnamectl hostname pi-alpha
echo "Reboot, then leave this disk on pi-nas until the other boards need EEPROM programming."
