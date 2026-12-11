#!/bin/bash
# Read a private local secret; never recover credentials from documentation.

cluster_web_password() {
  local secret="${1:-${PI_CLUSTER_PASSWORD_FILE:-var/secrets/cluster.password}}"
  if [[ -n "${PI_WEB_PASSWORD:-}" ]]; then
    printf '%s\n' "$PI_WEB_PASSWORD"
    return 0
  fi
  python3 - "$secret" <<'PY'
import os
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
try:
    details = path.lstat()
except OSError:
    sys.exit("secret file is missing")
if not stat.S_ISREG(details.st_mode) or path.is_symlink():
    sys.exit("secret must be a regular file, not a symlink")
if details.st_uid != os.getuid() or details.st_mode & 0o077:
    sys.exit("secret must be owned by the current user and have mode 0600")
password = path.read_text(encoding="utf-8").strip()
if not 8 <= len(password) <= 512 or any(ord(char) < 32 for char in password):
    sys.exit("secret must contain 8–512 printable characters")
sys.stdout.write(password + "\n")
PY
}
