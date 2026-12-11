"""Pass prediction from published TLEs. Scheduling accuracy, not dish pointing."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

# IAU-1982 GMST, hours at 2000-01-01 12:00 UTC.
_GMST_J2000_HOURS = 18.697374558
_GMST_RATE = 24.06570982441908


def gmst_hours(dt: datetime) -> float:
    moment = dt.astimezone(timezone.utc)
    epoch = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
    days = (moment - epoch).total_seconds() / 86400.0
    return (_GMST_J2000_HOURS + _GMST_RATE * days) % 24.0


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float) -> tuple[float, float, float]:
    a = 6378.137
    flattening = 1.0 / 298.257223563
    e2 = flattening * (2.0 - flattening)
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    radius = a / math.sqrt(1.0 - e2 * sin_lat * sin_lat)
    x = (radius + alt_km) * cos_lat * math.cos(lon)
    y = (radius + alt_km) * cos_lat * math.sin(lon)
    z = (radius * (1.0 - e2) + alt_km) * sin_lat
    return x, y, z


def teme_to_ecef(position_km: tuple[float, float, float], dt: datetime) -> tuple[float, float, float]:
    theta = math.radians(gmst_hours(dt) * 15.0)
    x, y, z = position_km
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    return (x * cos_t + y * sin_t, -x * sin_t + y * cos_t, z)


def look_angles(
    observer_ecef: tuple[float, float, float],
    satellite_ecef: tuple[float, float, float],
    lat_deg: float,
    lon_deg: float,
) -> tuple[float, float, float]:
    rx = satellite_ecef[0] - observer_ecef[0]
    ry = satellite_ecef[1] - observer_ecef[1]
    rz = satellite_ecef[2] - observer_ecef[2]
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lon, cos_lon = math.sin(lon), math.cos(lon)
    south = sin_lat * cos_lon * rx + sin_lat * sin_lon * ry - cos_lat * rz
    east = -sin_lon * rx + cos_lon * ry
    up = cos_lat * cos_lon * rx + cos_lat * sin_lon * ry + sin_lat * rz
    north = -south
    slant = math.sqrt(rx * rx + ry * ry + rz * rz)
    elevation = math.degrees(math.asin(max(-1.0, min(1.0, up / slant))))
    azimuth = math.degrees(math.atan2(east, north)) % 360.0
    return azimuth, elevation, slant


def find_passes(samples: list[tuple[datetime, float, float]], min_el: float) -> list[dict]:
    groups: list[list[tuple[datetime, float, float]]] = []
    current: list[tuple[datetime, float, float]] = []
    for sample in samples:
        if sample[1] >= min_el:
            current.append(sample)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    passes = []
    for group in groups:
        peak = max(group, key=lambda item: item[1])
        passes.append(
            {
                "aos": group[0][0],
                "los": group[-1][0],
                "max_el": peak[1],
                "max_az": peak[2],
            }
        )
    return passes


def resolve_conflicts(passes: list[dict]) -> list[dict]:
    ordered = sorted(passes, key=lambda item: (-item["priority"], -item["max_el"], item["aos"]))
    kept: list[dict] = []
    for candidate in ordered:
        conflict = next((other for other in kept if _overlaps(candidate, other)), None)
        if conflict is None:
            candidate["status"] = "scheduled"
            candidate["reason"] = None
            kept.append(candidate)
        else:
            candidate["status"] = "skipped_conflict"
            candidate["reason"] = (
                f"overlaps a higher-priority pass of NORAD {conflict['norad']}"
            )
    return passes


def _overlaps(left: dict, right: dict) -> bool:
    return left["aos"] < right["los"] and right["aos"] < left["los"]


def parse_tle_catalog(text: str) -> list[dict]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    found = []
    index = 0
    while index < len(lines):
        name = ""
        if not lines[index].startswith("1 ") and index + 2 < len(lines):
            name = lines[index]
            index += 1
        if index + 1 >= len(lines):
            break
        line1, line2 = lines[index], lines[index + 1]
        if line1.startswith("1 ") and line2.startswith("2 "):
            norad = int(line1[2:7])
            found.append({"norad": norad, "name": name or f"NORAD {norad}", "line1": line1, "line2": line2})
            index += 2
        else:
            index += 1
    return found


def propagate(line1: str, line2: str, start: datetime, hours: float, step_seconds: int, observer: dict):
    from sgp4.api import Satrec, jday

    sat = Satrec.twoline2rv(line1, line2)
    obs = geodetic_to_ecef(observer["lat"], observer["lon"], observer["alt_m"] / 1000.0)
    moment = start.astimezone(timezone.utc)
    stop = moment + timedelta(hours=hours)
    samples = []
    while moment <= stop:
        jd, fr = jday(
            moment.year,
            moment.month,
            moment.day,
            moment.hour,
            moment.minute,
            moment.second + moment.microsecond / 1e6,
        )
        error, position, _velocity = sat.sgp4(jd, fr)
        if error == 0:
            satellite = teme_to_ecef(position, moment)
            azimuth, elevation, _slant = look_angles(obs, satellite, observer["lat"], observer["lon"])
            samples.append((moment, elevation, azimuth))
        moment += timedelta(seconds=step_seconds)
    return samples
