"""Receive-only RTL-SDR audio and atmospheric impulse primitives.

The FM pipeline sends audio to pi-beta's ALSA headphone device. The Pi 4
3.5 mm jack is output only; it is not a microphone or other audio sensor.
Atmospheric events are observed RF impulses, never lightning or storm
predictions. No command in this module transmits.

Hardware support is unverified. Tests use synthetic samples and fake processes.
"""

from __future__ import annotations

import array
import json
import math
import os
import statistics
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

from orbit.config import archive_root
from orbit.station import DeviceLock

HARDWARE_VERIFIED = False
FM_MIN_HZ = 87_500_000
FM_MAX_HZ = 108_000_000
ATMOSPHERICS_MIN_HZ = 29_000_000
ATMOSPHERICS_MAX_HZ = 31_000_000


def _finite_frequency(value: float, minimum: int, maximum: int) -> float:
    if isinstance(value, bool):
        raise ValueError("frequency must be a number in Hz")
    try:
        frequency = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("frequency must be a number in Hz") from exc
    if not math.isfinite(frequency) or not minimum <= frequency <= maximum:
        raise ValueError(f"frequency must be between {minimum} and {maximum} Hz")
    return frequency


def _frequency_arg(frequency: float) -> str:
    return str(int(frequency)) if frequency.is_integer() else str(frequency)


def fm_pipeline(frequency_hz: float) -> tuple[list[str], list[str]]:
    """Return rtl_fm and aplay argv for receive-only headphone playback.

    ``rtl_fm`` writes mono signed 16-bit PCM to stdout. ``aplay`` reads that
    pipe directly; no shell, command string, network player, or audio input is
    involved. The ALSA name is the expected Pi headphone card, but remains
    hardware-unverified.
    """
    frequency = _finite_frequency(frequency_hz, FM_MIN_HZ, FM_MAX_HZ)
    receiver = [
        "rtl_fm",
        "-f",
        _frequency_arg(frequency),
        "-M",
        "wbfm",
        "-s",
        "200000",
        "-r",
        "48000",
        "-",
    ]
    player = [
        "aplay",
        "-q",
        "-D",
        "plughw:Headphones,0",
        "-f",
        "S16_LE",
        "-c",
        "1",
        "-r",
        "48000",
    ]
    return receiver, player


def atmospherics_command(
    frequency_hz: float = 30_000_000,
    *,
    sample_rate: int = 2_048_000,
    gain_db: float = 32.8,
) -> list[str]:
    """Return a receive-only rtl_sdr argv tuned near 30 MHz.

    The tuner is used directly; no direct-sampling mode is assumed. Raw
    ``rtl_sdr`` output is unsigned 8-bit I/Q, so a caller using
    :class:`LightningDetector` must first convert it to signed 16-bit I/Q.
    """
    frequency = _finite_frequency(frequency_hz, ATMOSPHERICS_MIN_HZ, ATMOSPHERICS_MAX_HZ)
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or not 225_001 <= sample_rate <= 3_200_000:
        raise ValueError("sample_rate must be an integer from 225001 to 3200000")
    try:
        gain = float(gain_db)
    except (TypeError, ValueError) as exc:
        raise ValueError("gain_db must be finite") from exc
    if not math.isfinite(gain):
        raise ValueError("gain_db must be finite")
    return [
        "rtl_sdr",
        "-f",
        _frequency_arg(frequency),
        "-s",
        str(sample_rate),
        "-g",
        str(gain),
        "-",
    ]


class FMReceiver:
    """Own the locked rtl_fm -> aplay pipeline and its process lifecycle.

    ``start`` returns False when the shared SDR lock is already held. The
    process factory has the :class:`subprocess.Popen` interface and exists for
    deterministic, hardware-free tests. Executables and arguments are always
    supplied by :func:`fm_pipeline`, not by a caller-provided command.
    """

    def __init__(
        self,
        frequency_hz: float,
        *,
        process_factory: Callable = subprocess.Popen,
        lock: DeviceLock | None = None,
        stop_timeout: float = 3.0,
    ):
        self.receiver_command, self.player_command = fm_pipeline(frequency_hz)
        if not math.isfinite(stop_timeout) or stop_timeout <= 0:
            raise ValueError("stop_timeout must be positive and finite")
        self._factory = process_factory
        self._lock = lock or DeviceLock(archive_root() / "sdr.lock")
        self._stop_timeout = float(stop_timeout)
        self._receiver = None
        self._player = None

    @property
    def running(self) -> bool:
        return bool(
            self._receiver is not None
            and self._player is not None
            and self._receiver.poll() is None
            and self._player.poll() is None
        )

    def start(self) -> bool:
        if self.running:
            raise RuntimeError("FM receiver is already running")
        if not self._lock.acquire():
            return False
        try:
            self._receiver = self._factory(
                self.receiver_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            self._player = self._factory(
                self.player_command,
                stdin=self._receiver.stdout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            # Only aplay should retain the read end in the parent pipeline.
            self._receiver.stdout.close()
            return True
        except Exception:
            self._cleanup(suppress_errors=True)
            raise

    def stop(self) -> None:
        self._cleanup(suppress_errors=False)

    def _cleanup(self, *, suppress_errors: bool) -> None:
        receiver, self._receiver = self._receiver, None
        player, self._player = self._player, None
        processes = tuple(process for process in (receiver, player) if process is not None)
        first_error = None
        try:
            for process in processes:
                try:
                    if process.poll() is None:
                        process.terminate()
                except Exception as exc:
                    first_error = first_error or exc
            for process in processes:
                try:
                    process.wait(timeout=self._stop_timeout)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                        process.wait(timeout=self._stop_timeout)
                    except Exception as exc:
                        first_error = first_error or exc
                except Exception as exc:
                    first_error = first_error or exc
            for process in processes:
                for stream_name in ("stdin", "stdout", "stderr"):
                    stream = getattr(process, stream_name, None)
                    try:
                        if stream is not None and not stream.closed:
                            stream.close()
                    except Exception as exc:
                        first_error = first_error or exc
        finally:
            self._lock.release()
        if first_error is not None and not suppress_errors:
            raise first_error

    def __enter__(self):
        if not self.start():
            raise RuntimeError("RTL-SDR is locked by another process")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.stop()
        return False


class AtmosphericsReceiver:
    """Read unsigned RTL-SDR I/Q, detect impulses, and retain observations.

    The background thread only reads the receiver and appends local events. It
    never executes a command supplied by a remote caller.
    """

    def __init__(
        self,
        frequency_hz: float = 30_000_000,
        *,
        process_factory: Callable = subprocess.Popen,
        lock: DeviceLock | None = None,
        event_store: "LightningEventStore | None" = None,
        detector: "LightningDetector | None" = None,
    ):
        self.command = atmospherics_command(frequency_hz)
        self.frequency_hz = frequency_hz
        self._factory = process_factory
        self._lock = lock or DeviceLock(archive_root() / "sdr.lock")
        self._events = event_store or LightningEventStore()
        self._detector = detector or LightningDetector(frequency_hz)
        self._process = None
        self._thread = None
        self.error: str | None = None

    @property
    def running(self) -> bool:
        return bool(
            self._process is not None
            and self._thread is not None
            and self._thread.is_alive()
            and self._process.poll() is None
        )

    def start(self) -> bool:
        if self.running:
            raise RuntimeError("Atmospheric receiver is already running")
        if not self._lock.acquire():
            return False
        try:
            self._process = self._factory(
                self.command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            self._thread = threading.Thread(target=self._read, name="atlas-atmospherics", daemon=True)
            self._thread.start()
            return True
        except Exception:
            self.stop()
            raise

    def _read(self) -> None:
        process = self._process
        try:
            while process is not None and process.stdout is not None:
                chunk = process.stdout.read(65_536)
                if not chunk:
                    break
                # rtl_sdr emits unsigned 8-bit I/Q. Center and scale every I and
                # Q component to signed 16-bit for LightningDetector.
                converted = array.array("h", ((value - 128) << 8 for value in chunk))
                if sys.byteorder != "little":
                    converted.byteswap()
                for event in self._detector.consume(converted.tobytes()):
                    self._events.append(event)
        except Exception as exc:  # Process and filesystem failures become state, not fake events.
            self.error = str(exc)[:300]
        finally:
            self._lock.release()

    def stop(self) -> None:
        process, self._process = self._process, None
        thread, self._thread = self._thread, None
        try:
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                if process.stdout is not None:
                    process.stdout.close()
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=3)
        finally:
            self._lock.release()


class LightningDetector:
    """Detect short signed-16 I/Q power impulses above a robust baseline.

    A median of recent non-impulse window powers adapts to the noise floor;
    candidate impulses do not raise that baseline. ``level_db`` is the power
    excess over the baseline, not a calibrated field-strength measurement.
    Events are observations only and do not predict lightning or storms.
    """

    def __init__(
        self,
        frequency_hz: float = 30_000_000,
        *,
        window_samples: int = 256,
        threshold_db: float = 12.0,
        baseline_windows: int = 31,
        min_interval_s: float = 1.0,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        if isinstance(window_samples, bool) or not isinstance(window_samples, int) or window_samples < 1:
            raise ValueError("window_samples must be a positive integer")
        if isinstance(baseline_windows, bool) or not isinstance(baseline_windows, int) or baseline_windows < 1:
            raise ValueError("baseline_windows must be a positive integer")
        if not math.isfinite(threshold_db) or threshold_db <= 0:
            raise ValueError("threshold_db must be positive and finite")
        if not math.isfinite(min_interval_s) or min_interval_s < 0:
            raise ValueError("min_interval_s must be non-negative and finite")
        frequency = _finite_frequency(frequency_hz, 1, 2_000_000_000)
        self.frequency_hz = int(frequency) if frequency.is_integer() else frequency
        self.window_samples = window_samples
        self.threshold_db = float(threshold_db)
        self.min_interval_s = float(min_interval_s)
        self._background = deque(maxlen=baseline_windows)
        self._baseline = None
        self._pending = bytearray()
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic = monotonic
        self._last_event = None

    @property
    def baseline_power(self) -> float | None:
        return self._baseline

    def consume(self, chunk: bytes) -> list[dict]:
        """Consume arbitrary chunks, retaining partial samples and windows."""
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("I/Q chunks must be bytes-like")
        self._pending.extend(chunk)
        events = []
        window_bytes = self.window_samples * 4
        while len(self._pending) >= window_bytes:
            raw = bytes(self._pending[:window_bytes])
            del self._pending[:window_bytes]
            power = self._window_power(raw)
            if self._baseline is None:
                self._background.append(power)
                self._baseline = power
                continue
            level_db = 10.0 * math.log10(max(power, 1e-12) / max(self._baseline, 1e-12))
            if level_db < self.threshold_db:
                self._background.append(power)
                self._baseline = float(statistics.median(self._background))
                continue
            now = self._monotonic()
            if self._last_event is not None and now - self._last_event < self.min_interval_s:
                continue
            self._last_event = now
            moment = self._clock()
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            moment = moment.astimezone(timezone.utc)
            events.append(
                {
                    "kind": "atmospheric_impulse",
                    "frequency_hz": self.frequency_hz,
                    "timestamp": moment.isoformat().replace("+00:00", "Z"),
                    "level_db": round(level_db, 3),
                    "note": "Observed RF impulse only; not a lightning or storm prediction.",
                }
            )
        return events

    def _window_power(self, raw: bytes) -> float:
        energy = 0
        count = 0
        for in_phase, quadrature in struct.iter_unpack("<hh", raw):
            energy += in_phase * in_phase + quadrature * quadrature
            count += 2
        return energy / count


class LightningEventStore:
    """Append observed events to bounded JSONL under archive_root()/lightning.

    Both retained event count and total file size are capped. If either cap is
    exceeded, oldest events are discarded atomically. Oversized single events
    are rejected rather than silently truncating JSON.
    """

    def __init__(
        self,
        directory: Path | None = None,
        *,
        max_events: int = 10_000,
        max_bytes: int = 10_000_000,
    ):
        if isinstance(max_events, bool) or not isinstance(max_events, int) or max_events < 1:
            raise ValueError("max_events must be a positive integer")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        self.directory = Path(directory) if directory is not None else archive_root() / "lightning"
        self.path = self.directory / "events.jsonl"
        self.max_events = max_events
        self.max_bytes = max_bytes

    def recent(self, limit: int = 32) -> list[dict]:
        """Return newest valid observations first without creating the archive."""
        limit = max(1, min(int(limit), 100))
        if not self.path.is_file():
            return []
        with self.path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 1_000_000))
            lines = handle.read().splitlines()
        found = []
        for raw in reversed(lines[-limit * 4 :]):
            try:
                event = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(event, dict) and event.get("kind") == "atmospheric_impulse":
                found.append(event)
            if len(found) >= limit:
                break
        return found

    def append(self, event: Mapping) -> Path:
        line = (json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(line) > self.max_bytes:
            raise ValueError("event exceeds max_bytes")
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as handle:
            handle.write(line)
        lines = self.path.read_bytes().splitlines(keepends=True)
        if len(lines) <= self.max_events and sum(map(len, lines)) <= self.max_bytes:
            return self.path
        retained = []
        size = 0
        for existing in reversed(lines):
            if len(retained) >= self.max_events or size + len(existing) > self.max_bytes:
                break
            retained.append(existing)
            size += len(existing)
        retained.reverse()
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_bytes(b"".join(retained))
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
        return self.path

