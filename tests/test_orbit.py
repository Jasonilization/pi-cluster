import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import urlopen

from orbit import agents, predict, station
from orbit.config import load_cluster, roles_for
from orbit.dashboard import Handler
from orbit.db import add_observation, connect, insert_pass, iso, utcnow
from orbit.sense import metrics_from_rgb


class OrbitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORBIT_ROOT"] = self.tmp.name
        os.environ["ORBIT_HOSTNAME"] = "pi-beta"
        os.environ.pop("NVIDIA_API_KEY", None)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("ORBIT_ROOT", None)
        os.environ.pop("ORBIT_HOSTNAME", None)
        os.environ.pop("ORBIT_CONFIG", None)

    def test_roles_follow_the_cluster_map(self):
        self.assertIn("sdr", roles_for("pi-beta"))
        self.assertIn("camera", roles_for("pi-gamma"))
        self.assertIn("archive", roles_for("pi-alpha"))
        self.assertEqual(roles_for("pi-epsilon"), [])
        names = [sat["name"] for sat in load_cluster()["satellites"]]
        self.assertEqual(names, ["METEOR-M2 3", "METEOR-M2 4"])
        self.assertTrue(any(item["name"] == "NOAA APT" for item in load_cluster()["excluded"]))

    def test_published_meteor_tle_propagates(self):
        line1 = "1 59051U 24039A   26317.16705785  .00000026  00000+0  31390-4 0  9993"
        line2 = "2 59051  98.7243 274.7376 0008127  97.3333 262.8769 14.22443093140442"
        self.assertEqual(len(line1), 69)
        self.assertEqual(len(line2), 69)
        start = datetime(2026, 11, 13, 4, 0, tzinfo=timezone.utc)
        samples = predict.propagate(line1, line2, start, 0.1, 60, load_cluster()["observer"])
        self.assertGreater(len(samples), 0)
        self.assertTrue(all(-90 <= sample[1] <= 90 for sample in samples))

    def test_gmst_and_look_angles(self):
        moment = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
        self.assertAlmostEqual(predict.gmst_hours(moment), 18.697374558, places=6)
        observer = predict.geodetic_to_ecef(0, 0, 0)
        azimuth, elevation, _slant = predict.look_angles(observer, (observer[0] + 500, observer[1], observer[2]), 0, 0)
        self.assertGreater(elevation, 89)
        azimuth, elevation, _slant = predict.look_angles(observer, (observer[0], observer[1] + 500, observer[2]), 0, 0)
        self.assertAlmostEqual(elevation, 0, delta=0.2)
        self.assertAlmostEqual(azimuth, 90, delta=0.2)

    def test_scheduler_stores_a_tle_and_keeps_it_for_twelve_hours(self):
        catalog = (
            "METEOR-M2 4\n"
            "1 59051U 24039A   26317.16705785  .00000026  00000+0  31390-4 0  9993\n"
            "2 59051  98.7243 274.7376 0008127  97.3333 262.8769 14.22443093140442\n"
        )
        calls = []

        def fetch(norad: int) -> str:
            calls.append(norad)
            if norad != 59051:
                raise OSError("no network")
            return catalog

        first = station.update_tles(fetch)
        self.assertIn(59051, first["fetched"])
        self.assertTrue(any(item["norad"] == 57166 for item in first["errors"]))
        second = station.update_tles(fetch)
        self.assertEqual(calls.count(59051), 1)
        self.assertIn(59051, second["fetched"])
        self.assertGreaterEqual(station.plan()["passes"], 0)

    def test_pass_conflicts_keep_the_higher_priority_target(self):
        start = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
        samples = []
        for minute in range(0, 30):
            moment = start + timedelta(minutes=minute)
            elevation = 30 if 5 <= minute <= 20 else 0
            samples.append((moment, elevation, 180))
        windows = predict.find_passes(samples, 20)
        self.assertEqual(len(windows), 1)
        low = dict(windows[0], norad=57166, priority=80, name="METEOR-M2 3")
        high = dict(windows[0], norad=59051, priority=100, name="METEOR-M2 4")
        predict.resolve_conflicts([low, high])
        self.assertEqual(high["status"], "scheduled")
        self.assertEqual(low["status"], "skipped_conflict")

    def test_satdump_command_uses_one_receiver(self):
        command = station.satdump_command(
            load_cluster()["satellites"][1],
            Path("/tmp/orbit-out"),
            600,
        )
        self.assertEqual(command[0:4], ["satdump", "live", "meteor_m2-x_lrpt", str(Path("/tmp/orbit-out"))])
        self.assertIn("137900000", command)
        self.assertIn("M2-4", command)
        self.assertNotIn("--bias", command)

    def test_sdr_lock_is_exclusive(self):
        path = Path(self.tmp.name) / "sdr.lock"
        first = station.DeviceLock(path)
        second = station.DeviceLock(path)
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        first.release()
        self.assertTrue(second.acquire())
        second.release()

    def test_missing_receiver_is_recorded_and_not_retried_immediately(self):
        now = utcnow()
        with connect() as con:
            insert_pass(
                con,
                {
                    "norad": 59051,
                    "name": "METEOR-M2 4",
                    "aos": iso(now - timedelta(minutes=1)),
                    "los": iso(now + timedelta(minutes=12)),
                    "max_el": 42,
                    "max_az": 10,
                    "priority": 100,
                    "status": "scheduled",
                },
            )
        original_probe = station.probe_rtlsdr
        original_which = station.shutil.which
        station.probe_rtlsdr = lambda: {"present": False, "identity": None, "detail": "test"}
        station.shutil.which = lambda _name: None
        try:
            first = station.capture_due("pi-beta")
            second = station.capture_due("pi-beta")
        finally:
            station.probe_rtlsdr = original_probe
            station.shutil.which = original_which
        self.assertEqual(first["status"], "hardware_unavailable")
        self.assertEqual(second["status"], "idle")
        with connect() as con:
            row = con.execute("SELECT status, metadata FROM observations").fetchone()
        self.assertEqual(row["status"], "hardware_unavailable")
        self.assertIn("137900000", row["metadata"])

    def test_retention_deletes_old_decoded_iq_only(self):
        root = Path(self.tmp.name)
        raw = root / "sessions" / "pass" / "baseband.cs16"
        image = root / "sessions" / "pass" / "msu.png"
        failed = root / "sessions" / "fail" / "keep.cs16"
        original = root / "decoded" / "keep.png"
        for path in (raw, image, failed, original):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"data")
        old = iso(utcnow() - timedelta(days=8))
        with connect() as con:
            add_observation(
                con,
                {
                    "kind": "satellite",
                    "status": "decoded",
                    "started_at": old,
                    "ended_at": old,
                    "raw_path": str(raw),
                    "image_path": str(image),
                    "metadata": {},
                },
            )
            add_observation(
                con,
                {
                    "kind": "satellite",
                    "status": "decode_failed",
                    "started_at": old,
                    "ended_at": old,
                    "raw_path": str(failed),
                    "image_path": str(original),
                    "metadata": {},
                },
            )
            add_observation(
                con,
                {
                    "kind": "satellite",
                    "status": "decoded",
                    "started_at": old,
                    "ended_at": old,
                    "raw_path": str(original),
                    "image_path": str(image),
                    "metadata": {},
                },
            )
        result = station.apply_retention()
        self.assertIn(str(raw.resolve()), result["deleted_iq"])
        self.assertFalse(raw.exists())
        self.assertTrue(image.exists())
        self.assertTrue(failed.exists())
        self.assertTrue(original.exists())

    def test_sky_metric_is_a_heuristic(self):
        bright = bytes([220, 220, 220]) * 16
        dark = bytes([10, 10, 30]) * 16
        first = metrics_from_rgb(4, 4, bright)
        second = metrics_from_rgb(4, 4, dark, first["thumb"])
        self.assertGreater(first["cloud_score"], 0.9)
        self.assertLess(second["cloud_score"], 0.1)
        self.assertGreater(second["change_score"], 0.25)
        self.assertTrue(first["heuristic"])

    def test_agent_skips_without_a_key(self):
        result = agents.cached_completion("research", "same prompt")
        self.assertTrue(result["skipped"])
        again = agents.cached_completion("research", "same prompt")
        self.assertTrue(again["skipped"])

    @unittest.skipUnless(os.name == "posix", "POSIX key-file modes require POSIX")
    def test_world_readable_key_is_refused(self):
        key = Path(self.tmp.name) / "nim.key"
        key.write_text("secret")
        key.chmod(0o644)
        config = dict(load_cluster())
        config["nim"] = dict(config["nim"], key_file=str(key))
        path = Path(self.tmp.name) / "cluster.json"
        path.write_text(json.dumps(config))
        os.environ["ORBIT_CONFIG"] = str(path)
        with self.assertRaises(PermissionError):
            agents.load_api_key()

    def test_hosted_agent_requires_explicit_opt_in(self):
        with mock.patch.dict(os.environ, {"NVIDIA_API_KEY": "test-key"}, clear=False):
            os.environ.pop("ORBIT_AI_ENABLED", None)
            result = agents.cached_completion("research", "not sent")
        self.assertTrue(result["skipped"])
        self.assertIn("not explicitly enabled", result["reason"])

    def test_nim_endpoint_is_fixed_and_prompt_is_redacted_in_one_request(self):
        with mock.patch("urllib.request.urlopen") as request:
            with self.assertRaises(agents.NimUnavailable):
                agents._post_chat("https://example.com/v1", "secret-key", "model", "prompt")
            request.assert_not_called()

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return json.dumps({"choices": [{"message": {"content": "bounded reply"}}]}).encode()

        with mock.patch("urllib.request.urlopen", return_value=Response()) as request:
            text = agents._post_chat(
                agents.APPROVED_NVIDIA_BASE,
                "secret-key",
                "model",
                "password=do-not-send person@example.com",
            )
        self.assertEqual(text, "bounded reply")
        request.assert_called_once()
        sent = request.call_args.args[0]
        self.assertEqual(sent.full_url, agents.APPROVED_NVIDIA_BASE + "/chat/completions")
        self.assertNotIn(b"do-not-send", sent.data)
        self.assertNotIn(b"person@example.com", sent.data)
        self.assertNotIn(b"secret-key", sent.data)

    def test_dashboard_reads_the_database(self):
        with connect() as con:
            add_observation(
                con,
                {
                    "kind": "satellite",
                    "name": "METEOR-M2 4",
                    "status": "decoded",
                    "started_at": iso(utcnow()),
                    "metadata": {"scientific_product": "original"},
                },
            )
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        port = httpd.server_address[1]
        try:
            page_response = urlopen(f"http://127.0.0.1:{port}/")
            page = page_response.read().decode()
            page_response.close()
            api_response = urlopen(f"http://127.0.0.1:{port}/api/status?status=decoded")
            payload = json.loads(api_response.read().decode())
            api_response.close()
            with self.assertRaises(HTTPError) as missing:
                urlopen(f"http://127.0.0.1:{port}/media/image/1")
            missing.exception.close()
        finally:
            httpd.shutdown()
        self.assertIn("PROJECT", page)
        self.assertEqual(payload["observations"][0]["status"], "decoded")
        self.assertEqual(payload["observer"]["approximate"], True)
        self.assertEqual(missing.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
