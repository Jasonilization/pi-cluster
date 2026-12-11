"""The beta agent's small, allowlisted receiver action surface."""

from __future__ import annotations

import os
import shutil

from orbit.radio import AtmosphericsReceiver, FMReceiver, LightningEventStore


class RadioRuntime:
    def __init__(self, enabled: bool | None = None):
        self.enabled = os.environ.get("ATLAS_RADIO_ENABLE") == "1" if enabled is None else enabled
        self.fm: FMReceiver | None = None
        self.atmospherics: AtmosphericsReceiver | None = None
        self.frequency_hz: float | None = None
        self.radio_error: str | None = None
        self.detector_error: str | None = None
        self.events = LightningEventStore()
        self.results: list[dict] = []

    def _availability(self, binaries: tuple[str, ...]) -> tuple[bool, str | None]:
        if not self.enabled:
            return False, "Receiver control is disabled. Set ATLAS_RADIO_ENABLE=1 on pi-beta after hardware validation."
        missing = [name for name in binaries if shutil.which(name) is None]
        if missing:
            return False, "Missing receiver software on pi-beta: " + ", ".join(missing) + "."
        return True, None

    def _refresh(self) -> None:
        if self.fm is not None and not self.fm.running:
            self.radio_error = self.radio_error or "The FM process exited; check the SDR lock, USB device, and ALSA headphone output."
            try:
                self.fm.stop()
            except Exception as exc:
                self.radio_error = str(exc)[:300]
            self.fm = None
        if self.atmospherics is not None and not self.atmospherics.running:
            self.detector_error = self.atmospherics.error or self.detector_error or "The atmospheric receiver exited."
            try:
                self.atmospherics.stop()
            except Exception as exc:
                self.detector_error = str(exc)[:300]
            self.atmospherics = None

    def report(self) -> tuple[dict, dict, list[dict]]:
        self._refresh()
        radio_available, radio_reason = self._availability(("rtl_fm", "aplay"))
        detector_available, detector_reason = self._availability(("rtl_sdr",))
        if self.fm is not None and self.fm.running:
            radio_status = "playing"
            radio_reason = None
        elif self.radio_error:
            radio_status = "failed"
            radio_reason = self.radio_error
        else:
            radio_status = "idle" if radio_available else "unavailable"
        if self.atmospherics is not None and self.atmospherics.running:
            detector_status = "detecting"
            detector_reason = None
        elif self.detector_error:
            detector_status = "failed"
            detector_reason = self.detector_error
        else:
            detector_status = "idle" if detector_available else "unavailable"
        note = "Observed RF impulses only; not lightning or storm prediction."
        if detector_reason:
            note += " " + detector_reason
        radio = {
            "available": radio_available,
            "status": radio_status,
            "frequency_hz": self.frequency_hz if self.fm is not None else None,
            "audio_output": "Pi 4 3.5 mm headphone output (ALSA plughw:Headphones,0)",
            "reason": radio_reason,
        }
        events = [
            {
                "at": event["timestamp"],
                "frequency_hz": event["frequency_hz"],
                "level_db": event["level_db"],
            }
            for event in self.events.recent(32)
            if {"timestamp", "frequency_hz", "level_db"} <= event.keys()
        ]
        lightning = {
            "available": detector_available,
            "status": detector_status,
            "events": events,
            "note": note,
        }
        results, self.results = self.results, []
        return radio, lightning, results

    def execute(self, action: dict) -> None:
        action_id = str(action.get("id") or "")
        kind = str(action.get("kind") or "")
        ok = False
        error = None
        try:
            if kind == "radio.play":
                frequency = float((action.get("payload") or {})["frequency_hz"])
                if self.fm is not None:
                    self.fm.stop()
                    self.fm = None
                receiver = FMReceiver(frequency)
                if not receiver.start():
                    raise RuntimeError("RTL-SDR is locked by satellite capture or atmospheric detection")
                self.fm = receiver
                self.frequency_hz = frequency
                self.radio_error = None
            elif kind == "radio.stop":
                if self.fm is not None:
                    self.fm.stop()
                    self.fm = None
                self.radio_error = None
            elif kind == "lightning.start":
                if self.atmospherics is not None and self.atmospherics.running:
                    ok = True
                else:
                    receiver = AtmosphericsReceiver(event_store=self.events)
                    if not receiver.start():
                        raise RuntimeError("RTL-SDR is locked by satellite capture or FM playback")
                    self.atmospherics = receiver
                    self.detector_error = None
                    ok = True
            elif kind == "lightning.stop":
                if self.atmospherics is not None:
                    self.atmospherics.stop()
                    self.atmospherics = None
                self.detector_error = None
            else:
                raise RuntimeError("Action is not in the receiver allowlist")
            if kind in {"radio.play", "radio.stop", "lightning.start", "lightning.stop"}:
                ok = True
        except Exception as exc:
            error = str(exc)[:300]
            if kind.startswith("radio."):
                self.radio_error = error
            elif kind.startswith("lightning."):
                self.detector_error = error
        self.results.append({"id": action_id, "ok": ok, "error": error})

    def close(self) -> None:
        if self.fm is not None:
            self.fm.stop()
            self.fm = None
        if self.atmospherics is not None:
            self.atmospherics.stop()
            self.atmospherics = None
