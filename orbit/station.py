"""Scheduling, exclusive RTL-SDR capture, and retention."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orbit import predict
from orbit.config import archive_root, load_cluster, satellite_by_norad
from orbit.db import (
    add_observation,
    claim_sdr_job,
    clear_future_schedule,
    connect,
    finish_job,
    insert_pass,
    iso,
    rows,
    upsert_tle,
    utcnow,
)

CELESTRAK = "https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=tle"
RAW_SUFFIXES = {".cs16", ".raw", ".iq", ".wav", ".cf32", ".cu8"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


class DeviceLock:
    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def _try_lock(self) -> bool:
        try:
            import fcntl

            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except ImportError:
            pass
        except BlockingIOError:
            return False
        try:
            import msvcrt

            self.handle.seek(0)
            msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except (ImportError, OSError):
            return False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+")
        if not self._try_lock():
            self.handle.close()
            self.handle = None
            return False
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(f"{os.getpid()}\n")
        self.handle.flush()
        return True

    def release(self) -> None:
        if self.handle is None:
            return
        try:
            import fcntl

            fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        except ImportError:
            try:
                import msvcrt

                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            except (ImportError, OSError, ValueError):
                pass
        self.handle.close()
        self.handle = None


def satdump_command(sat: dict, output: Path, timeout_s: int) -> list[str]:
    cluster = load_cluster()
    command = [
        "satdump",
        "live",
        sat["pipeline"],
        str(output),
        "--source",
        "rtlsdr",
        "--samplerate",
        str(cluster["sample_rate"]),
        "--frequency",
        str(sat["frequency_hz"]),
        "--gain",
        str(cluster["gain_db"]),
        "--timeout",
        str(timeout_s),
        "--finish_processing",
        "--satellite_number",
        sat["satellite_number"],
    ]
    if cluster.get("bias_tee"):
        command.append("--bias")
    return command


def update_tles(fetch=None) -> dict:
    cluster = load_cluster()
    fetched = []
    errors = []
    now = iso(utcnow())
    for sat in cluster["satellites"]:
        try:
            if not _tle_stale(sat["norad"]):
                fetched.append(sat["norad"])
                continue
            text = fetch(sat["norad"]) if fetch else _download_tle(sat["norad"])
            parsed = predict.parse_tle_catalog(text)
            match = next((item for item in parsed if item["norad"] == sat["norad"]), None)
            if match is None:
                raise ValueError(f"no TLE for NORAD {sat['norad']}")
            with connect() as con:
                upsert_tle(con, match["norad"], match["name"], match["line1"], match["line2"], now)
            fetched.append(sat["norad"])
        except Exception as exc:
            errors.append({"norad": sat["norad"], "error": str(exc)})
    return {"fetched": fetched, "errors": errors}


def _tle_stale(norad: int) -> bool:
    with connect() as con:
        row = con.execute("SELECT fetched_at FROM tle WHERE norad=?", (norad,)).fetchone()
    if row is None:
        return True
    fetched = datetime.strptime(row["fetched_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return utcnow() - fetched > timedelta(hours=12)


def _download_tle(norad: int) -> str:
    request = urllib.request.Request(
        CELESTRAK.format(norad=norad),
        headers={"User-Agent": "pi-cluster-orbit/0.1"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8", "replace")


def plan(now: datetime | None = None) -> dict:
    cluster = load_cluster()
    moment = (now or utcnow()).astimezone(timezone.utc)
    planned = []
    with connect() as con:
        clear_future_schedule(con, iso(moment))
        tles = rows(con, "SELECT * FROM tle")
        existing = rows(
            con,
            "SELECT aos, los FROM passes WHERE status NOT IN ('scheduled', 'skipped_conflict')",
        )
        for tle in tles:
            sat = satellite_by_norad(tle["norad"])
            if sat is None:
                continue
            samples = predict.propagate(
                tle["line1"],
                tle["line2"],
                moment,
                cluster["plan_hours"],
                cluster["step_seconds"],
                cluster["observer"],
            )
            for window in predict.find_passes(samples, cluster["min_elevation_deg"]):
                window.update(
                    {
                        "norad": sat["norad"],
                        "name": sat["name"],
                        "priority": sat["priority"],
                        "aos": iso(window["aos"]),
                        "los": iso(window["los"]),
                    }
                )
                if any(window["aos"] < item["los"] and item["aos"] < window["los"] for item in existing):
                    continue
                planned.append(window)
        for window in predict.resolve_conflicts(planned):
            insert_pass(con, window)
    return {"passes": len(planned)}


def expire_passes(now: datetime | None = None) -> None:
    moment = iso(now or utcnow())
    with connect() as con:
        con.execute(
            """
            UPDATE jobs SET status='missed'
            WHERE status='scheduled' AND pass_id IN (
                SELECT id FROM passes WHERE status='scheduled' AND los < ?
            )
            """,
            (moment,),
        )
        con.execute(
            "UPDATE passes SET status='missed' WHERE status='scheduled' AND los < ?",
            (moment,),
        )


def capture_due(node: str, runner=None) -> dict:
    cluster = load_cluster()
    now = utcnow()
    expire_passes(now)
    lead = now + timedelta(seconds=cluster["capture_lead_seconds"])
    with connect() as con:
        job = claim_sdr_job(con, node, iso(now), iso(lead), iso(now - timedelta(minutes=5)))
        if job is None:
            return {"status": "idle"}
        claimed = dict(job)
    lock = DeviceLock(archive_root() / "sdr.lock")
    if not lock.acquire():
        with connect() as con:
            finish_job(con, claimed["job_id"], claimed["pass_id"], "scheduled", None)
            con.execute("UPDATE passes SET status='scheduled' WHERE id=?", (claimed["pass_id"],))
            con.execute("UPDATE jobs SET status='scheduled', claimed_by=NULL WHERE id=?", (claimed["job_id"],))
        return {"status": "locked"}
    try:
        return _run_capture(claimed, node, runner or _default_runner)
    finally:
        lock.release()


def _run_capture(job: dict, node: str, runner) -> dict:
    sat = satellite_by_norad(job["norad"])
    root = archive_root()
    session = root / "sessions" / f"{job['pass_id']}-{job['name'].replace(' ', '_')}"
    session.mkdir(parents=True, exist_ok=True)
    aos = datetime.strptime(job["aos"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    los = datetime.strptime(job["los"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    timeout_s = max(60, int((los - aos).total_seconds()) + 120)
    command = satdump_command(sat, session, timeout_s)
    started = iso(utcnow())
    device = probe_rtlsdr()
    metadata = {
        "node": node,
        "command": command,
        "gain_db": load_cluster()["gain_db"],
        "sample_rate": load_cluster()["sample_rate"],
        "bias_tee": load_cluster()["bias_tee"],
        "frequency_hz": sat["frequency_hz"],
        "pipeline": sat["pipeline"],
        "satellite_number": sat["satellite_number"],
        "device": device,
        "scientific_product": "decoded imagery is the original product; previews are separate",
    }
    log_path = root / "logs" / f"capture-{job['job_id']}.log"
    if shutil.which("satdump") is None or not device.get("present"):
        status = "hardware_unavailable"
        log_path.write_text(
            "Capture did not start.\n"
            f"satdump_on_path={shutil.which('satdump') is not None}\n"
            f"device={device}\n"
            f"command={' '.join(command)}\n"
        )
        result = {"returncode": None, "images": [], "raw": []}
    else:
        result = runner(command, session, log_path)
        images = result["images"]
        status = "decoded" if result["returncode"] == 0 and images else "decode_failed"
        if result["returncode"] not in (0, None):
            status = "capture_failed"
    image_path = str(result["images"][0]) if result["images"] else None
    raw_path = str(result["raw"][0]) if result["raw"] else None
    preview = _preview(result["images"][0], job["job_id"]) if result["images"] else None
    digest = _sha256(Path(image_path)) if image_path else None
    with connect() as con:
        obs_id = add_observation(
            con,
            {
                "job_id": job["job_id"],
                "kind": "satellite",
                "norad": job["norad"],
                "name": job["name"],
                "started_at": started,
                "ended_at": iso(utcnow()),
                "frequency_hz": sat["frequency_hz"],
                "status": status,
                "raw_path": raw_path,
                "image_path": image_path,
                "preview_path": str(preview) if preview else None,
                "metadata": metadata,
                "sha256": digest,
            },
        )
        if status == "hardware_unavailable":
            # The pass is still in the future. Try again, but not on every timer tick.
            con.execute(
                "UPDATE jobs SET status='scheduled', claimed_at=?, log_path=? WHERE id=?",
                (iso(utcnow()), str(log_path), job["job_id"]),
            )
            con.execute("UPDATE passes SET status='scheduled' WHERE id=?", (job["pass_id"],))
        else:
            finish_job(con, job["job_id"], job["pass_id"], status, str(log_path))
    return {"status": status, "observation_id": obs_id}


def _default_runner(command: list[str], session: Path, log_path: Path) -> dict:
    with log_path.open("w") as log:
        completed = subprocess.run(command, cwd=session, stdout=log, stderr=subprocess.STDOUT, check=False)
    images, raw = _classify(session)
    return {"returncode": completed.returncode, "images": images, "raw": raw}


def _classify(session: Path) -> tuple[list[Path], list[Path]]:
    images = []
    raw = []
    for path in session.rglob("*"):
        if not path.is_file() or "preview" in path.parts:
            continue
        suffix = path.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            images.append(path)
        elif suffix in RAW_SUFFIXES:
            raw.append(path)
    images.sort()
    raw.sort()
    return images, raw


def _preview(source: Path, job_id: int) -> Path | None:
    target = archive_root() / "previews" / f"{job_id}.jpg"
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(source) as image:
        image.thumbnail((960, 960))
        image.convert("RGB").save(target, "JPEG", quality=80)
    return target


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_rtlsdr() -> dict:
    binary = shutil.which("rtl_test") or shutil.which("rtl_eeprom")
    if binary is None:
        return {"present": False, "identity": None, "detail": "rtl_test is not installed"}
    try:
        completed = subprocess.run(
            [binary, "-t"] if binary.endswith("rtl_test") else [binary],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        text = ((exc.stdout or b"") + (exc.stderr or b"")).decode("utf-8", "replace")
        return {"present": "Found" in text or "RTL" in text, "identity": text.strip()[:500], "detail": "timed out"}
    text = (completed.stdout or "") + (completed.stderr or "")
    present = completed.returncode == 0 or "Found" in text or "RTL" in text
    return {"present": bool(present), "identity": text.strip()[:500], "detail": f"exit {completed.returncode}"}


def apply_retention(now: datetime | None = None) -> dict:
    """Delete successful IQ only after the configured hold. Never delete imagery."""
    cluster = load_cluster()
    moment = now or utcnow()
    cutoff = moment - timedelta(days=cluster["iq_hold_days_after_decode"])
    deleted = []
    root = archive_root().resolve()
    with connect() as con:
        candidates = rows(
            con,
            """
            SELECT id, raw_path, image_path, ended_at, status
            FROM observations
            WHERE kind='satellite' AND status='decoded' AND raw_path IS NOT NULL
            """,
        )
        # Bound each maintenance pass; a later timer tick continues the work.
        for row in candidates[:25]:
            ended = datetime.strptime(row["ended_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            path = Path(row["raw_path"]).resolve()
            image = Path(row["image_path"]) if row["image_path"] else None
            if ended > cutoff or image is None or not image.is_file():
                continue
            if root not in path.parents:
                continue
            relative = path.relative_to(root)
            if relative.parts[0] not in {"raw", "sessions"}:
                continue
            path.unlink(missing_ok=True)
            con.execute("UPDATE observations SET raw_path=NULL WHERE id=?", (row["id"],))
            deleted.append(str(path))
    return {"deleted_iq": deleted}
