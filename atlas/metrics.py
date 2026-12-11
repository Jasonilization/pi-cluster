"""Readings from the machine this process is running on."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import time
from pathlib import Path


def collect() -> dict:
    memory_used, memory_total = _memory()
    return {
        "hostname": socket.gethostname(),
        "model": _model(),
        "os": platform.platform(),
        "cpu_percent": _cpu_percent(),
        "memory_used": memory_used,
        "memory_total": memory_total,
        "temperature_c": _temperature(),
        "uptime_seconds": _uptime(),
        "disks": _disks(),
        "net": _network(),
        "services": _services(),
    }


def _model() -> str:
    device = Path("/proc/device-tree/model")
    if device.is_file():
        return device.read_text(encoding="utf-8", errors="replace").strip("\x00").strip()
    if shutil.which("sysctl"):
        try:
            return subprocess.check_output(["sysctl", "-n", "hw.model"], text=True).strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    return platform.machine()


def _cpu_percent() -> float | None:
    stat = Path("/proc/stat")
    if stat.is_file():
        first = _proc_cpu(stat.read_text(encoding="utf-8"))
        time.sleep(0.2)
        second = _proc_cpu(stat.read_text(encoding="utf-8"))
        total = second[0] - first[0]
        idle = second[1] - first[1]
        if total <= 0:
            return None
        return round(100.0 * (1.0 - idle / total), 1)
    if shutil.which("top"):
        try:
            out = subprocess.check_output(["top", "-l", "2", "-n", "0", "-s", "0"], text=True, timeout=8)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
            return None
        last = ""
        for line in out.splitlines():
            if line.startswith("CPU usage:"):
                last = line
        percents = [token for token in last.replace(",", " ").split() if token.endswith("%")]
        if len(percents) < 3:
            return None
        try:
            idle_value = float(percents[-1][:-1])
        except ValueError:
            return None
        return round(max(0.0, min(100.0, 100.0 - idle_value)), 1)
    if os.name == "nt":
        try:
            import ctypes

            class FileTime(ctypes.Structure):
                _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]

            def _system_times() -> tuple[int, int]:
                idle = FileTime()
                kernel = FileTime()
                user = FileTime()
                ok = ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
                if not ok:
                    raise OSError("GetSystemTimes failed")
                idle_total = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
                # Kernel time already includes idle time on Windows, so the
                # total span is kernel + user and idle is a part of it.
                total_span = ((kernel.dwHighDateTime << 32) | kernel.dwLowDateTime) + ((user.dwHighDateTime << 32) | user.dwLowDateTime)
                return total_span, idle_total

            first_total, first_idle = _system_times()
            time.sleep(0.2)
            second_total, second_idle = _system_times()
            total = second_total - first_total
            idle_delta = second_idle - first_idle
            if total <= 0:
                return None
            return round(max(0.0, min(100.0, 100.0 * (1.0 - idle_delta / total))), 1)
        except (OSError, AttributeError):
            return None
    return None


def _proc_cpu(text: str) -> tuple[int, int]:
    parts = [int(item) for item in text.splitlines()[0].split()[1:]]
    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
    return sum(parts), idle


def _memory() -> tuple[int, int]:
    info = Path("/proc/meminfo")
    if info.is_file():
        values = {}
        for line in info.read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.strip().split()[0]) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
        return max(0, total - available), total
    if shutil.which("sysctl") and shutil.which("vm_stat"):
        try:
            total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
            stat = subprocess.check_output(["vm_stat"], text=True)
        except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
            return 0, 0
        page = 4096
        pages: dict[str, int] = {}
        for line in stat.splitlines():
            if line.startswith("Mach Virtual Memory Statistics"):
                if "page size of" in line:
                    page = int(line.split("page size of")[1].split()[0])
                continue
            if ":" not in line:
                continue
            key, raw = line.split(":", 1)
            number = raw.strip().strip(".").split()
            if number and number[0].isdigit():
                pages[key.strip()] = int(number[0])
        used_pages = pages.get("Pages active", 0) + pages.get("Pages wired down", 0) + pages.get("Pages occupied by compressor", 0)
        return used_pages * page, total
    if os.name == "nt":
        try:
            import ctypes

            class MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatusEx()
            status.dwLength = ctypes.sizeof(MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total = int(status.ullTotalPhys)
                return max(0, total - int(status.ullAvailPhys)), total
        except (OSError, AttributeError):
            return 0, 0
    return 0, 0


def _temperature() -> float | None:
    zone = Path("/sys/class/thermal/thermal_zone0/temp")
    if zone.is_file():
        try:
            raw = int(zone.read_text(encoding="utf-8").strip())
        except ValueError:
            return None
        return round(raw / 1000.0, 1) if raw > 1000 else float(raw)
    return None


def _uptime() -> float:
    path = Path("/proc/uptime")
    if path.is_file():
        return float(path.read_text(encoding="utf-8").split()[0])
    if shutil.which("sysctl"):
        try:
            raw = subprocess.check_output(["sysctl", "-n", "kern.boottime"], text=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            return 0.0
        # { sec = 1700000000, usec = 0 }
        for token in raw.replace(",", " ").replace("=", " ").split():
            if token.isdigit() and len(token) >= 9:
                return max(0.0, time.time() - int(token))
    return 0.0


def _disks() -> list[dict]:
    if os.name == "nt":
        # Git-Bash df reports POSIX mounts that do not map to Windows drives;
        # enumerate real drive roots instead.
        rows = []
        for code in range(ord("A"), ord("Z") + 1):
            root = f"{chr(code)}:\\"
            try:
                usage = shutil.disk_usage(root)
            except OSError:
                continue
            if usage.total > 0:
                rows.append({"mount": root, "used": usage.used, "total": usage.total})
        if rows:
            return rows
        usage = shutil.disk_usage(str(Path.cwd()))
        return [{"mount": str(Path.cwd()), "used": usage.used, "total": usage.total}]
    if not shutil.which("df"):
        usage = shutil.disk_usage("/")
        return [{"mount": "/", "used": usage.used, "total": usage.total}]
    try:
        out = subprocess.check_output(["df", "-P", "-k"], text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        usage = shutil.disk_usage("/")
        return [{"mount": "/", "used": usage.used, "total": usage.total}]
    rows = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        mount = parts[-1]
        source = parts[0]
        if source.startswith(("devfs", "map", "tmpfs")) or mount.startswith(("/dev", "/System/Volumes")):
            continue
        if mount not in ("/", "/srv/nas", "/boot/firmware") and not mount.startswith("/Volumes"):
            continue
        try:
            total = int(parts[1]) * 1024
            used = int(parts[2]) * 1024
        except ValueError:
            continue
        rows.append({"mount": mount, "used": used, "total": total})
    return rows or [{"mount": "/", "used": 0, "total": 0}]


def _network() -> list[dict]:
    proc = Path("/proc/net/dev")
    if proc.is_file():
        rows = []
        for line in proc.read_text(encoding="utf-8").splitlines()[2:]:
            name, _, rest = line.partition(":")
            parts = rest.split()
            if name.strip() == "lo" or len(parts) < 9:
                continue
            rows.append({"name": name.strip(), "rx_bytes": int(parts[0]), "tx_bytes": int(parts[8])})
        return rows
    if not shutil.which("netstat"):
        return []
    try:
        out = subprocess.check_output(["netstat", "-ib", "-n"], text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    rows = []
    seen = set()
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 10 or not parts[2].startswith("<Link"):
            continue
        name = parts[0]
        if name in seen or name.startswith(("lo", "gif", "stf")):
            continue
        try:
            rx = int(parts[6])
            tx = int(parts[9])
        except ValueError:
            continue
        seen.add(name)
        rows.append({"name": name, "rx_bytes": rx, "tx_bytes": tx})
    return rows


def _services() -> list[dict]:
    found = []
    if shutil.which("systemctl"):
        units = ("smbd", "nmbd", "orbit-dashboard", "orbit-dispatch.timer", "pihole-FTL", "AdGuardHome")
        for unit in units:
            try:
                load = subprocess.check_output(
                    ["systemctl", "show", "-p", "LoadState", "--value", unit],
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()
            except (subprocess.CalledProcessError, FileNotFoundError):
                continue
            if load == "not-found":
                continue
            try:
                state = subprocess.check_output(
                    ["systemctl", "is-active", unit], text=True, stderr=subprocess.DEVNULL
                ).strip()
            except subprocess.CalledProcessError as exc:
                state = (exc.output or "inactive").strip() or "inactive"
            found.append({"name": unit, "status": state})
    if os.environ.get("ATLAS_NODE_NAME") == "pi-beta" and shutil.which("pgrep"):
        running = subprocess.call(["pgrep", "-x", "satdump"], stdout=subprocess.DEVNULL) == 0
        found.append({"name": "satdump", "status": "running" if running else "inactive"})
    return found
