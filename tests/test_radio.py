import io
import json
import math
import os
import struct
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from orbit import radio
from orbit.station import DeviceLock


class FakeProcess:
    def __init__(self, command, **kwargs):
        self.command = command
        self.kwargs = kwargs
        self.stdout = io.BytesIO() if kwargs.get("stdout") == subprocess.PIPE else None
        self.stdin = kwargs.get("stdin")
        self.stderr = None
        self.returncode = None
        self.terminated = False
        self.killed = False
        self.wait_timeouts = []

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout):
        self.wait_timeouts.append(timeout)
        if self.returncode is None:
            raise subprocess.TimeoutExpired(self.command, timeout)
        return self.returncode


class ProcessFactory:
    def __init__(self, fail_at=None):
        self.calls = []
        self.processes = []
        self.fail_at = fail_at

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if self.fail_at == len(self.processes):
            raise OSError("injected process startup failure")
        process = FakeProcess(command, **kwargs)
        self.processes.append(process)
        return process


def iq_window(value, samples):
    return struct.pack("<hh", value, -value) * samples


class RadioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous_root = os.environ.get("ORBIT_ROOT")
        os.environ["ORBIT_ROOT"] = self.tmp.name

    def tearDown(self):
        if self.previous_root is None:
            os.environ.pop("ORBIT_ROOT", None)
        else:
            os.environ["ORBIT_ROOT"] = self.previous_root
        self.tmp.cleanup()

    def test_fm_frequency_bounds_and_receive_only_commands(self):
        for frequency in (radio.FM_MIN_HZ, 98_500_000, radio.FM_MAX_HZ):
            receiver, player = radio.fm_pipeline(frequency)
            self.assertEqual(receiver[0], "rtl_fm")
            self.assertEqual(str(int(frequency)), receiver[receiver.index("-f") + 1])
            self.assertIn("wbfm", receiver)
            self.assertEqual(player[0], "aplay")
            self.assertIn("plughw:Headphones,0", player)
            self.assertNotIn("-t", receiver)
        for frequency in (87_499_999, 108_000_001, 0, -98_500_000, math.nan, math.inf):
            with self.subTest(frequency=frequency), self.assertRaises(ValueError):
                radio.fm_pipeline(frequency)

    def test_atmospherics_command_uses_tuner_not_direct_sampling(self):
        command = radio.atmospherics_command()
        self.assertEqual(command[0], "rtl_sdr")
        self.assertEqual(command[command.index("-f") + 1], "30000000")
        self.assertNotIn("-D", command)
        self.assertNotIn("direct", " ".join(command).lower())
        self.assertEqual(command[-1], "-")
        with self.assertRaises(ValueError):
            radio.atmospherics_command(20_000_000)

    def test_fm_pipeline_uses_argv_and_never_a_shell(self):
        factory = ProcessFactory()
        receiver = radio.FMReceiver(101_100_000, process_factory=factory)
        self.assertTrue(receiver.start())
        try:
            self.assertEqual(len(factory.calls), 2)
            for command, kwargs in factory.calls:
                self.assertIsInstance(command, list)
                self.assertTrue(all(isinstance(argument, str) for argument in command))
                self.assertIs(kwargs["shell"], False)
            self.assertIs(factory.calls[1][1]["stdin"], factory.processes[0].stdout)
            self.assertTrue(factory.processes[0].stdout.closed)
        finally:
            receiver.stop()

    def test_lock_conflict_and_stop_cleanup(self):
        path = Path(self.tmp.name) / "sdr.lock"
        held = DeviceLock(path)
        self.assertTrue(held.acquire())
        factory = ProcessFactory()
        receiver = radio.FMReceiver(98_500_000, process_factory=factory, lock=DeviceLock(path))
        self.assertFalse(receiver.start())
        self.assertEqual(factory.calls, [])
        held.release()

        self.assertTrue(receiver.start())
        processes = list(factory.processes)
        receiver.stop()
        self.assertFalse(receiver.running)
        self.assertTrue(all(process.terminated for process in processes))
        self.assertTrue(all(process.wait_timeouts == [3.0] for process in processes))
        available = DeviceLock(path)
        self.assertTrue(available.acquire())
        available.release()
        receiver.stop()  # Idempotent and does not spawn or reap anything else.

    def test_failed_player_start_reaps_sdr_and_releases_lock(self):
        path = Path(self.tmp.name) / "sdr.lock"
        factory = ProcessFactory(fail_at=1)
        receiver = radio.FMReceiver(98_500_000, process_factory=factory, lock=DeviceLock(path))
        with self.assertRaises(OSError):
            receiver.start()
        self.assertEqual(len(factory.processes), 1)
        self.assertTrue(factory.processes[0].terminated)
        self.assertTrue(factory.processes[0].wait_timeouts)
        self.assertFalse(receiver.running)
        available = DeviceLock(path)
        self.assertTrue(available.acquire())
        available.release()

    def test_constant_background_is_quiet_across_chunk_boundaries(self):
        detector = radio.LightningDetector(window_samples=64)
        quiet = iq_window(100, 64)
        for _ in range(20):
            midpoint = len(quiet) // 2 + 1
            self.assertEqual(detector.consume(quiet[:midpoint]), [])
            self.assertEqual(detector.consume(quiet[midpoint:]), [])
        self.assertIsNotNone(detector.baseline_power)

    def test_real_impulse_has_utc_frequency_and_relative_level(self):
        moment = datetime(2026, 12, 5, 12, 34, 56, 123456, tzinfo=timezone.utc)
        detector = radio.LightningDetector(
            frequency_hz=30_000_000,
            window_samples=64,
            threshold_db=12,
            clock=lambda: moment,
        )
        self.assertEqual(detector.consume(iq_window(100, 64)), [])
        impulse = iq_window(3000, 64)
        self.assertEqual(detector.consume(impulse[:7]), [])
        events = detector.consume(impulse[7:])
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["kind"], "atmospheric_impulse")
        self.assertEqual(event["frequency_hz"], 30_000_000)
        self.assertEqual(event["timestamp"], "2026-12-05T12:34:56.123456Z")
        self.assertGreater(event["level_db"], 12)
        self.assertIn("not a lightning or storm prediction", event["note"])

    def test_impulses_are_throttled_without_inflating_baseline(self):
        now = [10.0]
        detector = radio.LightningDetector(
            window_samples=32,
            min_interval_s=1.0,
            monotonic=lambda: now[0],
        )
        quiet = iq_window(100, 32)
        impulse = iq_window(3000, 32)
        detector.consume(quiet)
        baseline = detector.baseline_power
        self.assertEqual(len(detector.consume(impulse)), 1)
        now[0] += 0.25
        self.assertEqual(detector.consume(impulse), [])
        now[0] += 1.0
        self.assertEqual(len(detector.consume(impulse)), 1)
        self.assertEqual(detector.baseline_power, baseline)

    def test_jsonl_persistence_is_bounded_by_count(self):
        store = radio.LightningEventStore(Path(self.tmp.name) / "lightning", max_events=3, max_bytes=100_000)
        for index in range(7):
            store.append({"sequence": index, "kind": "atmospheric_impulse"})
        lines = store.path.read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual([json.loads(line)["sequence"] for line in lines], [4, 5, 6])

    def test_jsonl_persistence_is_bounded_by_size_and_uses_archive(self):
        store = radio.LightningEventStore(max_events=1000, max_bytes=500)
        self.assertEqual(store.directory, Path(self.tmp.name) / "lightning")
        for index in range(20):
            store.append({"sequence": index, "payload": "x" * 80})
        raw = store.path.read_bytes()
        self.assertLessEqual(len(raw), 500)
        events = [json.loads(line) for line in raw.splitlines()]
        self.assertLess(len(events), 20)
        self.assertEqual(events[-1]["sequence"], 19)
        with self.assertRaises(ValueError):
            radio.LightningEventStore(max_bytes=20).append({"too_large": "x" * 100})

    def test_atmospheric_receiver_converts_unsigned_iq_and_persists_impulses(self):
        raw = bytes([129, 127] * 32 + [228, 28] * 32)
        processes = []

        def factory(command, **kwargs):
            process = FakeProcess(command, **kwargs)
            process.stdout = io.BytesIO(raw)
            processes.append(process)
            return process

        events = radio.LightningEventStore(Path(self.tmp.name) / "lightning")
        detector = radio.LightningDetector(window_samples=32, min_interval_s=0)
        receiver = radio.AtmosphericsReceiver(
            process_factory=factory,
            lock=DeviceLock(Path(self.tmp.name) / "sdr.lock"),
            event_store=events,
            detector=detector,
        )
        self.assertTrue(receiver.start())
        receiver._thread.join(timeout=2)
        receiver.stop()
        retained = events.recent()
        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0]["kind"], "atmospheric_impulse")
        self.assertGreater(retained[0]["level_db"], 12)
        self.assertEqual(len(processes), 1)
        self.assertIs(processes[0].kwargs["shell"], False)

    def test_atmospheric_receiver_respects_the_shared_lock(self):
        path = Path(self.tmp.name) / "sdr.lock"
        held = DeviceLock(path)
        self.assertTrue(held.acquire())
        factory = ProcessFactory()
        receiver = radio.AtmosphericsReceiver(process_factory=factory, lock=DeviceLock(path))
        self.assertFalse(receiver.start())
        self.assertEqual(factory.calls, [])
        held.release()

    def test_hardware_remains_unverified(self):
        self.assertIs(radio.HARDWARE_VERIFIED, False)


if __name__ == "__main__":
    unittest.main()
