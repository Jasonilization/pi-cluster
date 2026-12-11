"""Read an Orbit archive when one is actually on this machine."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def read_orbit(path: Path | None) -> dict:
    if path is None or not path.is_file():
        return {"available": False, "path": None, "passes": [], "observations": [], "cameras": []}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return {"available": False, "path": str(path), "passes": [], "observations": [], "cameras": []}
    conn.row_factory = sqlite3.Row
    try:
        passes = [
            dict(row)
            for row in conn.execute(
                "SELECT id, name, aos, los, max_el, status FROM passes ORDER BY aos DESC LIMIT 12"
            )
        ]
        observations = []
        for row in conn.execute(
            """
            SELECT id, name, kind, started_at, status, image_path, preview_path
            FROM observations ORDER BY started_at DESC LIMIT 12
            """
        ):
            item = dict(row)
            for key in ("image_path", "preview_path"):
                raw = item.get(key)
                item[key] = raw if raw and Path(raw).is_file() else None
            observations.append(item)
        cameras = [
            dict(row)
            for row in conn.execute(
                """
                SELECT node, camera, taken_at, path FROM metrics
                ORDER BY taken_at DESC LIMIT 8
                """
            )
        ]
    except sqlite3.Error:
        passes, observations, cameras = [], [], []
    finally:
        conn.close()
    for row in cameras:
        raw = row.get("path")
        row["path"] = raw if raw and Path(raw).is_file() else None
    return {
        "available": True,
        "path": str(path),
        "passes": passes,
        "observations": observations,
        "cameras": cameras,
    }
