"""Cluster configuration. Paths stay inside this repo or /srv/nas/orbit."""

from __future__ import annotations

import json
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parent


def load_cluster() -> dict:
    path = Path(os.environ.get("ORBIT_CONFIG", PACKAGE / "cluster.json"))
    with path.open() as handle:
        return json.load(handle)


def archive_root() -> Path:
    override = os.environ.get("ORBIT_ROOT")
    if override:
        root = Path(override)
    elif Path("/srv/nas").is_dir() and os.access("/srv/nas", os.W_OK):
        root = Path("/srv/nas/orbit")
    else:
        root = REPO / "var" / "orbit"
    for name in (
        "raw",
        "decoded",
        "camera",
        "processed",
        "previews",
        "timelapse",
        "reports",
        "logs",
        "calibration",
        "fixtures",
        "proposals",
        "nodes",
        "sessions",
    ):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def hostname() -> str:
    return os.environ.get("ORBIT_HOSTNAME") or os.uname().nodename.split(".")[0]


def roles_for(name: str | None = None) -> list[str]:
    cluster = load_cluster()
    return list(cluster.get("roles", {}).get(name or hostname(), []))


def satellite_by_norad(norad: int) -> dict | None:
    for sat in load_cluster()["satellites"]:
        if int(sat["norad"]) == int(norad):
            return sat
    return None
