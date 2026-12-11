#!/bin/bash
# Rewrite alpha's cloud-init login hash on an explicitly confirmed 128GB SSD.
# The 250GB Hitachi is bulk NAS media and is never selected as a boot target.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"

exec python3 - "$root" <<'PY'
import datetime
import os
import plistlib
import shutil
import stat
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
password = os.environ.get("PI_WEB_PASSWORD", "")
if not password:
    secret = Path(os.environ.get("PI_CLUSTER_PASSWORD_FILE", root / "var" / "secrets" / "cluster.password"))
    try:
        details = secret.lstat()
    except OSError:
        sys.exit(f"Private password file is missing: {secret}")
    if not stat.S_ISREG(details.st_mode) or secret.is_symlink():
        sys.exit("Password secret must be a regular file, not a symlink")
    if details.st_uid != os.getuid() or details.st_mode & 0o077:
        sys.exit("Password secret must be owned by you and have mode 0600")
    password = secret.read_text(encoding="utf-8").strip()
if not 8 <= len(password) <= 512:
    sys.exit("Private login password is missing or invalid")

MIN_BYTES = 100_000_000_000
MAX_BYTES = 140_000_000_000


def diskutil(*args):
    return subprocess.check_output(["diskutil", *args])


def whole_disks():
    listing = plistlib.loads(diskutil("list", "-plist", "external", "physical"))
    return listing.get("AllDisksAndPartitions") or []


def info(device):
    return plistlib.loads(diskutil("info", "-plist", device))


def boot_partition(disk):
    fats = []
    for part in disk.get("Partitions") or []:
        content = str(part.get("Content") or "")
        size = int(part.get("Size") or 0)
        if "FAT" in content.upper() or content == "Windows_FAT_32":
            if size < 2 * 1024 * 1024 * 1024:
                fats.append(part)
    if len(fats) != 1:
        sys.exit(f"{disk.get('DeviceIdentifier')} does not have one FAT boot partition")
    return fats[0]


requested = os.environ.get("PI_ALPHA_SSD", "").strip()
if not requested:
    sys.exit("Set PI_ALPHA_SSD to alpha's confirmed external 128GB whole-disk identifier (for example disk4).")
candidates = [disk for disk in whole_disks() if disk.get("DeviceIdentifier") == requested]
if len(candidates) != 1:
    sys.exit(f"{requested} is not the sole matching external physical disk; refusing to write")
disk = candidates[0]
details = info(requested)
size = int(details.get("Size") or disk.get("Size") or 0)
if details.get("Internal") or details.get("DeviceLocation") == "Internal":
    sys.exit(f"{requested} is internal; refusing to write")
if not MIN_BYTES <= size <= MAX_BYTES:
    sys.exit(f"{requested} is {size} bytes, outside the confirmed 128GB SSD guard")
if details.get("VirtualOrPhysical") == "Virtual":
    sys.exit(f"{requested} is virtual; refusing to write")

part = boot_partition(disk)
device = part["DeviceIdentifier"]
mount = part.get("MountPoint") or ""
if not mount:
    subprocess.check_call(["diskutil", "mount", device])
    mount = info(device).get("MountPoint") or ""
boot = Path(mount)
if not boot.is_dir() or not (boot / "user-data").is_file():
    sys.exit(f"{device} mounted without a Pi user-data file")

current = (boot / "user-data").read_text(encoding="utf-8")
if "hostname: pi-alpha" not in current and "hostname: pi-nas" not in current:
    sys.exit(f"{boot} is not alpha's boot partition")

openssl = next(
    (path for path in ("/opt/homebrew/opt/openssl@3/bin/openssl", "/usr/local/opt/openssl@3/bin/openssl") if Path(path).is_file()),
    None,
)
if openssl is None:
    sys.exit("Install openssl@3. The macOS crypt tool cannot make a SHA-512 hash.")
hashed = subprocess.check_output([openssl, "passwd", "-6", "-stdin"], input=password.encode()).decode().strip()
pieces = hashed.split("$")
if not (hashed.startswith("$6$") and len(pieces) == 4 and len(hashed) > 80):
    sys.exit("openssl did not return a SHA-512 hash; refusing to write it")

key_line = next((line.strip() for line in current.splitlines() if "ssh-ed25519" in line), "")
key_line = key_line.removeprefix("- ").strip()
if not key_line.startswith("ssh-ed25519 "):
    pub = Path.home() / ".ssh" / "id_ed25519_picluster.pub"
    if not pub.is_file():
        sys.exit("No pi-cluster SSH key on the boot partition or in ~/.ssh")
    key_line = pub.read_text(encoding="utf-8").strip()

stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
for name in ("user-data", "meta-data"):
    source = boot / name
    if source.is_file():
        shutil.copy2(source, boot / f"{name}.bak.{stamp}")

user_data = f"""#cloud-config
hostname: pi-alpha
manage_etc_hosts: true
timezone: Asia/Bangkok
keyboard:
  model: pc105
  layout: us
users:
  - name: jason
    groups: users,adm,dialout,audio,netdev,video,plugdev,cdrom,games,input,gpio,spi,i2c,render,sudo
    shell: /bin/bash
    lock_passwd: false
    passwd: '{hashed}'
    sudo: ALL=(ALL) ALL
    ssh_authorized_keys:
      - {key_line}
chpasswd:
  expire: false
  users:
    - name: jason
      password: '{hashed}'
      type: hash
enable_ssh: true
ssh_pwauth: true
"""
(boot / "user-data").write_text(user_data, encoding="utf-8")
(boot / "meta-data").write_text(f"instance-id: pi-alpha-repair-{stamp}\n", encoding="utf-8")
written = (boot / "user-data").read_text(encoding="utf-8")
if hashed not in written or written.count("$") < 6:
    sys.exit("boot partition write did not keep the full hash")
print(f"Repaired {boot}/user-data on explicitly selected SSD {requested}.")
print("Backups sit beside it. Eject the SSD, connect it to alpha's USB 3 port and Ethernet, then power on.")
subprocess.check_call(["diskutil", "eject", requested])
PY
