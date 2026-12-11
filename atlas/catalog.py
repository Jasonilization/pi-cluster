"""Inventory the control plane is allowed to name. Live readings come from agents."""

from __future__ import annotations

NODES = (
    {
        "name": "pi-alpha",
        "letter": "α",
        "role": "Samba, Orbit archive, scheduler, dashboard",
        "plane": "boot",
        "boot": "128GB SSD (planned; unverified)",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-beta",
        "letter": "β",
        "role": "SatDump, one RTL-SDR, one Meteor pass",
        "plane": "boot",
        "boot": "NFS from alpha",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-gamma",
        "letter": "γ",
        "role": "Camera stills every 5 minutes",
        "plane": "boot",
        "boot": "NFS from alpha",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-delta",
        "letter": "δ",
        "role": "Camera stills every 5 minutes",
        "plane": "boot",
        "boot": "NFS from alpha",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-epsilon",
        "letter": "ε",
        "role": "Pi-hole. Router keeps DHCP",
        "plane": "boot",
        "boot": "NFS from alpha",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-zeta",
        "letter": "ζ",
        "role": "AdGuard Home and timelapse encoding",
        "plane": "boot",
        "boot": "NFS from alpha",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-eta",
        "letter": "η",
        "role": "ATLAS control plane",
        "plane": "atlas",
        "boot": "Own media. Prefer the Pi 5",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-theta",
        "letter": "θ",
        "role": "Sites, applications, and APIs",
        "plane": "atlas",
        "boot": "Own media",
        "serial": None,
        "mac": None,
    },
    {
        "name": "pi-iota",
        "letter": "ι",
        "role": "Compute worker",
        "plane": "atlas",
        "boot": "Own media",
        "serial": None,
        "mac": None,
    },
)

SERVICES = (
    {"name": "samba", "title": "Samba", "node": "pi-alpha", "port": 445, "unit": "smbd", "purpose": "Share /srv/nas"},
    {"name": "orbit-dashboard", "title": "Orbit dashboard", "node": "pi-alpha", "port": 8088, "unit": "orbit-dashboard", "purpose": "Archive and pass view"},
    {"name": "orbit-scheduler", "title": "Orbit scheduler", "node": "pi-alpha", "port": None, "unit": "orbit-dispatch.timer", "purpose": "Pass planning"},
    {"name": "satdump", "title": "SatDump", "node": "pi-beta", "port": None, "unit": "satdump", "purpose": "Meteor-M2 LRPT"},
    {"name": "camera-a", "title": "Camera A", "node": "pi-gamma", "port": None, "unit": None, "purpose": "Stills every 5 minutes"},
    {"name": "camera-b", "title": "Camera B", "node": "pi-delta", "port": None, "unit": None, "purpose": "Stills every 5 minutes"},
    {"name": "pihole", "title": "Pi-hole", "node": "pi-epsilon", "port": 53, "unit": "pihole-FTL", "purpose": "Apartment DNS"},
    {"name": "adguard", "title": "AdGuard Home", "node": "pi-zeta", "port": 3000, "unit": "AdGuardHome", "purpose": "Spare resolver"},
    {"name": "timelapse", "title": "Timelapse", "node": "pi-zeta", "port": None, "unit": None, "purpose": "Daily encoding"},
)

# Recorded observation, not a live probe.
LAST_SWEEP = {
    "at": "2026-11-29T06:47:00+07:00",
    "note": "Home-LAN sweep from the Mac. Alpha did not answer. No external disk was attached.",
}

NODE_BY_NAME = {node["name"]: node for node in NODES}
SERVICE_BY_NAME = {service["name"]: service for service in SERVICES}
ONLINE_SECONDS = 45
COMPUTE_NODE = "pi-iota"
