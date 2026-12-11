#!/bin/bash
# Run once on each of the other five Pis while this same HDD is plugged in.
# Records serial/MAC and sets Network Boot (0xf21). Do not run this on pi-nas.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo $0" >&2
  exit 1
fi

SERIAL="$(grep Serial /proc/cpuinfo | awk '{print substr($3, length($3)-7)}')"
MAC="$(ethtool -P eth0 2>/dev/null | awk '{print $NF}')"
echo "serial $SERIAL"
echo "mac    $MAC"
echo "Copy those into inventory.txt on the Mac, then this script will set Network Boot."

raspi-config nonint do_boot_order B3
echo "=== bootloader (want BOOT_ORDER=0xf21) ==="
vcgencmd bootloader_config || true
echo "Power off, move the disk to the next board (or back to pi-nas when finished)."
