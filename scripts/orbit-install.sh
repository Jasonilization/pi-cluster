#!/bin/bash
# Install Project Orbit onto a cluster Pi after netboot is already working.
# This does not change dnsmasq, TFTP, hostnames, or Pi-hole.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "sudo $0 [--install-packages]" >&2
  exit 1
fi

INSTALL_PACKAGES=0
if [[ "${1:-}" == "--install-packages" ]]; then
  INSTALL_PACKAGES=1
elif [[ -n "${1:-}" ]]; then
  echo "unknown argument: $1" >&2
  exit 1
fi

SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
NAME="$(hostname -s)"
case "$NAME" in
  pi-alpha|pi-nas|pi-beta|pi-gamma|pi-delta|pi-zeta) ;;
  pi-epsilon)
    echo "pi-epsilon stays on Pi-hole. Orbit is not installed on this board."
    exit 0
    ;;
  *)
    echo "Orbit installs on the cluster Pis after they are up. This host is ${NAME}." >&2
    exit 1
    ;;
esac

if [[ "$INSTALL_PACKAGES" -eq 1 ]]; then
  apt-get update
  apt-get install -y python3 python3-venv python3-pip
  case "$NAME" in
    pi-beta)
      apt-get install -y rtl-sdr
      if apt-cache show satdump >/dev/null 2>&1; then
        apt-get install -y satdump
      elif command -v satdump >/dev/null 2>&1; then
        echo "satdump is already on PATH."
      else
        deb="$(mktemp /tmp/satdump.XXXXXX.deb)"
        url="https://github.com/SatDump/SatDump/releases/download/1.2.2/satdump_1.2.2_arm64.deb"
        if curl -fL --retry 3 -o "$deb" "$url" && apt-get install -y "$deb"; then
          echo "Installed SatDump 1.2.2 from the upstream arm64 package."
        else
          echo "The satdump package is not in apt, and the 1.2.2 arm64 package did not install. See https://github.com/SatDump/SatDump before the first pass."
        fi
        rm -f "$deb"
      fi
      ;;
    pi-gamma|pi-delta)
      apt-get install -y ffmpeg || true
      apt-get install -y rpicam-apps || apt-get install -y libcamera-apps || true
      ;;
    *)
      apt-get install -y ffmpeg || true
      ;;
  esac
fi

mkdir -p /opt/pi-cluster
rsync -a --delete --exclude .git --exclude .venv --exclude var "$SOURCE/" /opt/pi-cluster/
python3 -m venv /opt/orbit-venv
/opt/orbit-venv/bin/pip install -r /opt/pi-cluster/requirements.txt

install -d -o jason -g jason /srv/nas/orbit
cat >/etc/systemd/system/orbit-dispatch.service <<'EOF'
[Unit]
Description=Project Orbit dispatch
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=jason
Group=jason
WorkingDirectory=/opt/pi-cluster
Environment=ORBIT_ROOT=/srv/nas/orbit
ExecStart=/opt/orbit-venv/bin/python -m orbit dispatch
EOF
cat >/etc/systemd/system/orbit-dispatch.timer <<'EOF'
[Unit]
Description=Run Project Orbit every minute

[Timer]
OnBootSec=45
OnUnitActiveSec=60
AccuracySec=5
Persistent=true

[Install]
WantedBy=timers.target
EOF

if [[ "$NAME" == "pi-alpha" || "$NAME" == "pi-nas" ]]; then
  IFACE="${IFACE:-eth0}"
  NAS_IP="$(ip -4 -o addr show dev "$IFACE" | awk '{print $4}' | awk -F/ '{print $1; exit}')"
  PREFIX="$(ip -4 -o addr show dev "$IFACE" | awk '{print $4}' | awk -F/ '{print $2; exit}')"
  NET="$(echo "$NAS_IP" | awk -F. '{print $1"."$2"."$3".0"}')"
  if [[ -n "$NAS_IP" && -n "$PREFIX" ]]; then
    echo "$NAS_IP" >/etc/pi-cluster-nas-ip
    MARK_BEGIN="# project-orbit begin"
    MARK_END="# project-orbit end"
    sed -i "/$MARK_BEGIN/,/$MARK_END/d" /etc/exports 2>/dev/null || true
    cat >>/etc/exports <<EOF
$MARK_BEGIN
/srv/nas/orbit ${NET}/${PREFIX}(rw,sync,no_subtree_check,no_root_squash)
$MARK_END
EOF
    exportfs -ra || true
  fi
  cat >/etc/systemd/system/orbit-dashboard.service <<'EOF'
[Unit]
Description=Project Orbit dashboard
After=network-online.target

[Service]
Type=simple
User=jason
Group=jason
WorkingDirectory=/opt/pi-cluster
Environment=ORBIT_ROOT=/srv/nas/orbit
ExecStart=/opt/orbit-venv/bin/python -m orbit dashboard
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
  systemctl enable --now orbit-dashboard.service
else
  NAS_IP=""
  if [[ -f /etc/pi-cluster-nas-ip ]]; then
    NAS_IP="$(cat /etc/pi-cluster-nas-ip)"
  elif [[ -r /proc/cmdline ]]; then
    NAS_IP="$(sed -n 's/.*nfsroot=\([0-9.]*\).*/\1/p' /proc/cmdline)"
  fi
  if [[ -n "$NAS_IP" ]]; then
    mkdir -p /srv/nas/orbit
    grep -q '/srv/nas/orbit' /etc/fstab || echo "${NAS_IP}:/srv/nas/orbit /srv/nas/orbit nfs rw,vers=3,noatime 0 0" >>/etc/fstab
    mount /srv/nas/orbit || true
  else
    echo "No boot-server address yet. Orbit will use a local archive until alpha exports /srv/nas/orbit."
  fi
fi

systemctl daemon-reload
systemctl enable --now orbit-dispatch.timer
echo "Orbit timer is enabled on ${NAME}. Dashboard, if this is alpha, listens on port 8088 for the LAN only."
echo "Put an NVIDIA key in /etc/orbit/nim.key mode 600, owned by jason, only if you want the agents to call NIM."
