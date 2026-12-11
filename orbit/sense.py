"""Cameras, sky measurements, and hardware discovery.

Cloud scores are heuristics from pixel statistics. They are not a meteorological product.
Moving-object hits are candidates, not confirmed meteors or satellite transits.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orbit.config import archive_root, hostname, load_cluster
from orbit.db import add_event, add_hardware, add_metric, connect, iso, upsert_node, utcnow
from orbit.station import probe_rtlsdr


def metrics_from_rgb(width: int, height: int, rgb: bytes, previous: list[int] | None = None) -> dict:
    if len(rgb) != width * height * 3:
        raise ValueError("rgb buffer does not match width and height")
    count = width * height
    brightness = 0.0
    bright_pixels = 0
    grad = 0.0
    grad_n = 0
    thumb = []
    step_x = max(1, width // 32)
    step_y = max(1, height // 32)
    for y in range(height):
        for x in range(width):
            index = (y * width + x) * 3
            red, green, blue = rgb[index], rgb[index + 1], rgb[index + 2]
            luma = (0.2126 * red) + (0.7152 * green) + (0.0722 * blue)
            brightness += luma
            spread = max(red, green, blue) - min(red, green, blue)
            if luma > 170 and spread < 40:
                bright_pixels += 1
            if x + 1 < width:
                nxt = rgb[index + 3]
                grad += abs(red - nxt)
                grad_n += 1
            if x % step_x == 0 and y % step_y == 0:
                thumb.append(int(luma))
    brightness /= count
    sharpness = grad / grad_n if grad_n else 0.0
    cloud_score = bright_pixels / count
    change = None
    if previous and len(previous) == len(thumb):
        change = sum(abs(a - b) for a, b in zip(thumb, previous)) / len(thumb) / 255.0
    return {
        "brightness": brightness,
        "sharpness": sharpness,
        "cloud_score": cloud_score,
        "change_score": change,
        "thumb": thumb,
        "heuristic": True,
    }


def camera_command(output: Path, profile: str) -> list[str] | None:
    tool = shutil.which("rpicam-still") or shutil.which("libcamera-still")
    if tool:
        command = [tool, "-o", str(output), "-n", "--immediate", "--width", "1920", "--height", "1080"]
        if profile == "night":
            # Starting night exposure, not a calibrated value.
            command += ["--shutter", "100000", "--gain", "8"]
        return command
    if Path("/dev/video0").exists() and shutil.which("ffmpeg"):
        return ["ffmpeg", "-y", "-f", "v4l2", "-i", "/dev/video0", "-frames:v", "1", str(output)]
    return None


def capture_still(node: str | None = None) -> dict:
    node = node or hostname()
    cluster = load_cluster()
    hour = datetime.now().astimezone().hour
    profile = "day" if 6 <= hour < 18 else "night"
    root = archive_root()
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    path = root / "camera" / node / stamp[:8] / f"{stamp}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    command = camera_command(path, profile)
    if command is None:
        with connect() as con:
            add_hardware(
                con,
                node,
                "camera",
                "not-detected",
                {"profile": profile, "detail": "no rpicam-still, libcamera-still, or /dev/video0"},
                iso(utcnow()),
            )
        return {"status": "hardware_unavailable", "profile": profile}
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0 or not path.is_file():
        return {
            "status": "capture_failed",
            "profile": profile,
            "detail": (completed.stderr or completed.stdout)[-500:],
        }
    measurement = _measure_file(path)
    previous = _previous_thumb(node)
    if measurement is not None:
        measurement = metrics_from_rgb(measurement["width"], measurement["height"], measurement["rgb"], previous)
        with connect() as con:
            add_metric(
                con,
                {
                    "node": node,
                    "camera": node,
                    "taken_at": iso(utcnow()),
                    "brightness": measurement["brightness"],
                    "sharpness": measurement["sharpness"],
                    "cloud_score": measurement["cloud_score"],
                    "change_score": measurement["change_score"],
                    "path": str(path),
                },
            )
            _maybe_event(con, node, path, measurement)
            _store_thumb(con, node, measurement["thumb"])
    return {"status": "captured", "path": str(path), "profile": profile, "interval": cluster["camera_interval_seconds"]}


def _measure_file(path: Path) -> dict | None:
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        small = rgb.resize((64, 64))
        data = small.tobytes()
        return {"width": small.width, "height": small.height, "rgb": data}


def _previous_thumb(node: str) -> list[int] | None:
    path = archive_root() / "calibration" / f"{node}-thumb.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def _store_thumb(con, node: str, thumb: list[int]) -> None:
    path = archive_root() / "calibration" / f"{node}-thumb.json"
    path.write_text(json.dumps(thumb))
    del con


def _maybe_event(con, node: str, path: Path, measurement: dict) -> None:
    change = measurement["change_score"]
    if change is None or change < 0.25:
        return
    add_event(
        con,
        {
            "node": node,
            "taken_at": iso(utcnow()),
            "kind": "brightness_change_candidate",
            "score": change,
            "path": str(path),
            "note": "Candidate only. A frame-to-frame change is not a confirmed meteor, transit, or other astronomical event.",
        },
    )


def camera_due(node: str | None = None) -> dict:
    node = node or hostname()
    interval = load_cluster()["camera_interval_seconds"]
    with connect() as con:
        latest = con.execute(
            "SELECT taken_at FROM metrics WHERE node=? ORDER BY taken_at DESC LIMIT 1",
            (node,),
        ).fetchone()
    if latest:
        taken = datetime.strptime(latest["taken_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if utcnow() - taken < timedelta(seconds=interval):
            return {"status": "waiting"}
    return capture_still(node)


def build_timelapse(node: str, day: str) -> dict:
    frames = sorted((archive_root() / "camera" / node / day).glob("*.jpg"))
    if len(frames) < 2:
        return {"status": "not_enough_frames", "frames": len(frames)}
    if shutil.which("ffmpeg") is None:
        return {"status": "ffmpeg_missing", "frames": len(frames)}
    target = archive_root() / "timelapse" / f"{node}-{day}.mp4"
    listing = archive_root() / "timelapse" / f"{node}-{day}.txt"
    listing.write_text("".join(f"file '{frame}'\n" for frame in frames))
    completed = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-r",
            "12",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 or not target.is_file():
        return {"status": "failed", "detail": (completed.stderr or "")[-400:]}
    return {"status": "written", "path": str(target), "frames": len(frames)}


def discover_local() -> dict:
    """Record what this machine can actually see. Missing hardware stays missing."""
    node = hostname()
    now = iso(utcnow())
    usb = _command(["lsusb"]) if shutil.which("lsusb") else "lsusb is not installed"
    cameras = []
    for tool in ("rpicam-still", "libcamera-still", "v4l2-ctl"):
        if shutil.which(tool):
            cameras.append(tool)
    video = Path("/dev/video0").exists()
    sdr = probe_rtlsdr()
    mem = _meminfo()
    payload = {
        "hostname": node,
        "cpu_count": os_cpu(),
        "mem_total_kb": mem.get("MemTotal"),
        "mem_available_kb": mem.get("MemAvailable"),
        "temperature_c": _temperature(),
        "usb": usb,
        "camera_tools": cameras,
        "video0": video,
        "sdr": sdr,
        "archive": str(archive_root()),
    }
    with connect() as con:
        upsert_node(con, node, payload, now)
        add_hardware(con, node, "sdr", sdr.get("identity") or "not-detected", sdr, now)
        add_hardware(
            con,
            node,
            "camera",
            ",".join(cameras) or "not-detected",
            {"video0": video},
            now,
        )
    (archive_root() / "nodes" / f"{node}.json").write_text(json.dumps(payload, indent=2, sort_keys=True))
    return payload


def os_cpu() -> int | None:
    try:
        import os

        return os.cpu_count()
    except Exception:
        return None


def _meminfo() -> dict:
    path = Path("/proc/meminfo")
    if not path.is_file():
        return {}
    info = {}
    for line in path.read_text().splitlines():
        key, _, rest = line.partition(":")
        info[key] = int(rest.strip().split()[0])
    return info


def _temperature() -> float | None:
    path = Path("/sys/class/thermal/thermal_zone0/temp")
    if not path.is_file():
        return None
    return int(path.read_text().strip()) / 1000.0


def _command(command: list[str]) -> str:
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    return (completed.stdout or completed.stderr or "").strip()[:2000]


def lan_names() -> dict:
    """Resolve the cluster names from this machine. Unresolved names are not invented."""
    names = [
        "pi-nas.local",
        "pi-alpha.local",
        "pi-beta.local",
        "pi-gamma.local",
        "pi-delta.local",
        "pi-epsilon.local",
        "pi-zeta.local",
    ]
    found = {}
    for name in names:
        try:
            found[name] = socket.getaddrinfo(name, None)[0][4][0]
        except socket.gaierror:
            found[name] = None
    return found
