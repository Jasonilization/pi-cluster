#!/bin/bash
# Share /srv/nas from the board that owns the disk. Not the netboot roots.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo bash $0" >&2
  exit 1
fi

NAME="$(hostname -s)"
if [[ "$NAME" != "pi-alpha" && "$NAME" != "pi-nas" ]]; then
  echo "Samba for the Hitachi disk is installed only on pi-alpha." >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=cluster-password.sh
source "$SOURCE/scripts/cluster-password.sh"
if ! PASS="$(cluster_web_password "${PI_CLUSTER_PASSWORD_FILE:-$SOURCE/var/secrets/cluster.password}")"; then
  echo "Create a private mode-0600 var/secrets/cluster.password file or set PI_WEB_PASSWORD, then run this again." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y samba
install -d -o jason -g jason /srv/nas

if ! grep -q '^\[nas\]' /etc/samba/smb.conf; then
  cat >>/etc/samba/smb.conf <<'EOF'

[nas]
   comment = Hitachi disk on pi-alpha
   path = /srv/nas
   browseable = yes
   read only = no
   guest ok = no
   valid users = jason
   hosts allow = 127.0.0.1 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16
   create mask = 0664
   directory mask = 0775
EOF
fi

if pdbedit -L 2>/dev/null | grep -q '^jason:'; then
  printf '%s\n%s\n' "$PASS" "$PASS" | smbpasswd -s jason
else
  printf '%s\n%s\n' "$PASS" "$PASS" | smbpasswd -s -a jason
fi
unset PASS

systemctl enable --now smbd nmbd
systemctl restart smbd nmbd
echo "Samba share \\\\$(hostname -s)\\nas is /srv/nas. Login jason, same password as SSH."
echo "The share is the disk on alpha. It does not include /nfs or /tftpboot."
