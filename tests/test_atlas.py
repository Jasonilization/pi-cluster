"""ATLAS API behaviour that can be proven without the Pis."""

from __future__ import annotations

import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import uvicorn
from fastapi.testclient import TestClient

from atlas.agent import build_report
from atlas.app import create_app
from atlas.compute_agent import ComputeWorker
from atlas.metrics import collect
from atlas.sdk import AtlasError, Client


class AtlasTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.app = create_app(self.root)
        self.client = TestClient(self.app)
        self.password = (self.root / "admin.password").read_text(encoding="utf-8").strip()
        self.agent = (self.root / "agents" / "pi-iota.token").read_text(encoding="utf-8").strip()

    def tearDown(self):
        self.tmp.cleanup()

    def token(self) -> str:
        response = self.client.post("/api/v1/auth/login", json={"username": "jason", "password": self.password})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["token"]

    def auth(self) -> dict:
        return {"Authorization": f"Bearer {self.token()}"}

    def test_readings_come_from_this_machine(self):
        sample = collect()
        self.assertGreater(sample["memory_total"], 0)
        self.assertGreaterEqual(sample["memory_used"], 0)
        self.assertLessEqual(sample["memory_used"], sample["memory_total"])
        self.assertIsInstance(sample["cpu_percent"], float)
        self.assertTrue(sample["disks"])
        self.assertGreater(sample["disks"][0]["total"], 0)

    def test_nodes_stay_offline_until_an_agent_reports(self):
        response = self.client.get("/api/v1/nodes", headers=self.auth())
        self.assertEqual(response.status_code, 200)
        body = response.json()["nodes"]
        self.assertEqual(len(body), 9)
        self.assertTrue(all(item["status"] == "offline" for item in body))
        self.assertTrue(all(item["cpu_percent"] is None for item in body))
        alpha = next(item for item in body if item["name"] == "pi-alpha")
        # Public repo: hardware identifiers stay in local notes only.
        self.assertIsNone(alpha["serial"])
        self.assertIsNone(alpha["mac"])

    def test_agent_report_is_the_only_way_a_node_comes_online(self):
        report = build_report("pi-iota")
        report["offers_compute"] = False
        denied = self.client.post("/api/v1/agents/report", json=report)
        self.assertEqual(denied.status_code, 401)
        accepted = self.client.post(
            "/api/v1/agents/report",
            json=report,
            headers={"Authorization": f"Bearer {self.agent}"},
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["commands"], "refused")
        nodes = self.client.get("/api/v1/nodes", headers=self.auth()).json()["nodes"]
        iota = next(item for item in nodes if item["name"] == "pi-iota")
        self.assertEqual(iota["status"], "online")
        self.assertEqual(iota["cpu_percent"], report["cpu_percent"])
        self.assertTrue(all(item["status"] == "offline" for item in nodes if item["name"] != "pi-iota"))

    def test_jobs_require_a_user_and_stay_queued_without_a_worker(self):
        script = "print(1)\n"
        anonymous = self.client.post("/api/v1/jobs", json={"name": "x", "runtime": "python", "script": script})
        self.assertEqual(anonymous.status_code, 401)
        created = self.client.post(
            "/api/v1/jobs",
            json={"name": "local-note", "runtime": "python", "script": script, "memory_mb": 128, "timeout_seconds": 5},
            headers=self.auth(),
        )
        self.assertEqual(created.status_code, 201, created.text)
        job = created.json()
        self.assertEqual(job["status"], "queued")
        self.assertIsNone(job["worker"])
        self.assertNotIn("script", job)
        logs = self.client.get(f"/api/v1/jobs/{job['id']}/logs", headers=self.auth()).json()
        self.assertEqual(logs["lines"], [])
        self.assertIsNone(logs["worker"])
        results = self.client.get(f"/api/v1/jobs/{job['id']}/results", headers=self.auth()).json()
        self.assertFalse(results["ready"])
        self.assertIsNone(results["result"])
        workers = self.client.get("/api/v1/workers", headers=self.auth()).json()
        self.assertEqual(workers["workers"], [])
        cancelled = self.client.post(f"/api/v1/jobs/{job['id']}/cancel", headers=self.auth())
        self.assertEqual(cancelled.json()["status"], "cancelled")

    def test_planned_controls_do_not_pretend_to_run(self):
        headers = self.auth()
        self.assertEqual(self.client.post("/api/v1/services/samba/restart", headers=headers).status_code, 409)
        self.assertEqual(self.client.post("/api/v1/hosting/apps", headers=headers).status_code, 409)
        self.assertEqual(self.client.post("/api/v1/terminal", headers=headers).status_code, 409)
        hosting = self.client.get("/api/v1/hosting", headers=headers).json()
        self.assertEqual(hosting["apps"], [])
        self.assertEqual(hosting["create"], "planned")
        self.assertEqual(self.client.get("/api/v1/terminal", headers=headers).json()["execute"], "planned")

    def test_bad_password_is_refused(self):
        response = self.client.post("/api/v1/auth/login", json={"username": "jason", "password": "nope"})
        self.assertEqual(response.status_code, 401)

    def test_agent_tokens_are_scoped_to_one_node(self):
        report = build_report("pi-gamma")
        response = self.client.post(
            "/api/v1/agents/report", json=report, headers={"Authorization": f"Bearer {self.agent}"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse((self.root / "agent.token").exists())
        if os.name == "posix":
            for path in (self.root / "agents").glob("*.token"):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual((self.root / "atlas.db").stat().st_mode & 0o777, 0o600)

    def test_expired_admin_sessions_are_refused(self):
        token = self.token()
        conn = sqlite3.connect(self.root / "atlas.db")
        try:
            conn.execute("UPDATE tokens SET expires_at='2000-01-01T00:00:00+00:00' WHERE kind='admin'")
            conn.commit()
        finally:
            conn.close()
        response = self.client.get("/api/v1/nodes", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_spa_cannot_read_outside_dist_and_unknown_api_is_json_404(self):
        traversal = self.client.get("/%2e%2e%2fREADME.md")
        self.assertEqual(traversal.status_code, 404)
        self.assertNotIn("pi-cluster", traversal.text)
        missing = self.client.get("/api/v1/not-a-route")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.headers["content-type"].split(";")[0], "application/json")

    def test_stale_node_has_no_live_metrics_or_throughput(self):
        report = build_report("pi-iota")
        accepted = self.client.post(
            "/api/v1/agents/report", json=report, headers={"Authorization": f"Bearer {self.agent}"}
        )
        self.assertEqual(accepted.status_code, 200)
        conn = sqlite3.connect(self.root / "atlas.db")
        try:
            conn.execute("UPDATE samples SET taken_at='2000-01-01T00:00:00+00:00'")
            conn.commit()
        finally:
            conn.close()
        headers = self.auth()
        detail = self.client.get("/api/v1/nodes/pi-iota", headers=headers).json()
        self.assertEqual(detail["node"]["status"], "offline")
        self.assertIsNone(detail["node"]["cpu_percent"])
        self.assertIsNone(detail["rate_bps"])
        self.assertIsNone(self.client.get("/api/v1/network", headers=headers).json()["throughput_bps"])

    def test_summary_is_bounded_and_deterministic_by_default(self):
        with mock.patch.dict(os.environ, {"ATLAS_AI_ENABLED": "0"}):
            response = self.client.post(
                "/api/v1/summary", json={"question": "What needs attention?"}, headers=self.auth()
            )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertIn("0 of 9 nodes", body["text"])
        self.assertIsNone(body["provider"])
        self.assertIn("deterministic", body["source"])
        self.assertLessEqual(len(body["text"]), 4000)

    def test_radio_commands_are_unavailable_without_a_beta_capability_report(self):
        state = self.client.get("/api/v1/radio", headers=self.auth())
        self.assertEqual(state.status_code, 200)
        self.assertFalse(state.json()["available"])
        self.assertEqual(state.json()["status"], "unreported")
        response = self.client.post(
            "/api/v1/radio/play", json={"frequency_hz": 98_500_000}, headers=self.auth()
        )
        self.assertEqual(response.status_code, 409)
        lightning = self.client.get("/api/v1/lightning", headers=self.auth()).json()
        self.assertFalse(lightning["available"])
        self.assertIn("not lightning or storm prediction", lightning["note"])

    def test_beta_receives_only_queued_allowlisted_receiver_actions(self):
        beta = (self.root / "agents" / "pi-beta.token").read_text(encoding="utf-8").strip()
        report = build_report("pi-beta")
        report["radio"] = {
            "available": True, "status": "idle", "frequency_hz": None,
            "audio_output": "3.5 mm headphone jack", "reason": None,
        }
        report["lightning"] = {
            "available": True, "status": "idle", "events": [],
            "note": "Observed RF impulses only; not lightning or storm prediction.",
        }
        headers = {"Authorization": f"Bearer {beta}"}
        self.assertEqual(self.client.post("/api/v1/agents/report", json=report, headers=headers).status_code, 200)
        queued = self.client.post(
            "/api/v1/radio/play", json={"frequency_hz": 98_500_000}, headers=self.auth()
        )
        self.assertEqual(queued.status_code, 200, queued.text)
        action_id = queued.json()["action"]["id"]
        delivered = self.client.post("/api/v1/agents/report", json=report, headers=headers)
        self.assertEqual(delivered.status_code, 200, delivered.text)
        self.assertEqual(delivered.json()["commands"], "refused")
        self.assertEqual(delivered.json()["actions"], [
            {"id": action_id, "kind": "radio.play", "payload": {"frequency_hz": 98_500_000.0}}
        ])
        report["action_results"] = [{"id": action_id, "ok": True, "error": None}]
        completed = self.client.post("/api/v1/agents/report", json=report, headers=headers)
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(self.app.state.store.action(action_id)["status"], "completed")

    def test_work_plan_requires_approval_and_returns_worker_logs_and_results(self):
        generated = {
            "summary": "Calculate and print one value.",
            "steps": [{
                "name": "calculate", "script": "print('planned-output')\nresult = 'planned-result'\n",
                "memory_mb": 128, "timeout_seconds": 5,
            }],
        }
        with mock.patch.dict(os.environ, {"ATLAS_AI_ENABLED": "1"}), mock.patch(
            "atlas.app.make_work_plan", return_value=generated
        ) as planner:
            created = self.client.post("/api/v1/work/plans", json={"ask": "calculate a value"}, headers=self.auth())
        self.assertEqual(created.status_code, 201, created.text)
        plan = created.json()
        self.assertEqual(plan["status"], "draft")
        planner.assert_called_once_with("calculate a value")
        queued = self.client.post(f"/api/v1/work/plans/{plan['id']}/queue", headers=self.auth())
        self.assertEqual(queued.status_code, 201, queued.text)
        job_id = queued.json()["jobs"][0]["id"]
        self.assertEqual(queued.json()["jobs"][0]["plan_id"], plan["id"])
        self.assertEqual(self.client.post(f"/api/v1/work/plans/{plan['id']}/queue", headers=self.auth()).status_code, 409)

        beta = (self.root / "agents" / "pi-beta.token").read_text(encoding="utf-8").strip()
        denied = self.client.post("/api/v1/worker/jobs/claim", headers={"Authorization": f"Bearer {beta}"})
        self.assertEqual(denied.status_code, 403)
        claimed = self.client.post("/api/v1/worker/jobs/claim", headers={"Authorization": f"Bearer {self.agent}"})
        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json()["job"]["script"], generated["steps"][0]["script"])
        self.assertEqual(self.client.post(f"/api/v1/jobs/{job_id}/cancel", headers=self.auth()).status_code, 409)
        completion = {"status": "completed", "log": "planned-output\n", "result": "planned-result"}
        finished = self.client.post(
            f"/api/v1/worker/jobs/{job_id}/complete", json=completion,
            headers={"Authorization": f"Bearer {self.agent}"},
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["status"], "completed")
        # Retrying a completion after a lost response is safe and idempotent.
        self.assertEqual(self.client.post(
            f"/api/v1/worker/jobs/{job_id}/complete", json=completion,
            headers={"Authorization": f"Bearer {self.agent}"},
        ).status_code, 200)
        logs = self.client.get(f"/api/v1/jobs/{job_id}/logs", headers=self.auth()).json()
        self.assertEqual(logs["lines"], ["planned-output"])
        result = self.client.get(f"/api/v1/jobs/{job_id}/results", headers=self.auth()).json()
        self.assertEqual(result, {"ready": True, "result": "planned-result"})

    def test_work_planning_is_disabled_without_explicit_ai_configuration(self):
        with mock.patch.dict(os.environ, {"ATLAS_AI_ENABLED": "0"}):
            response = self.client.post("/api/v1/work/plans", json={"ask": "calculate"}, headers=self.auth())
        self.assertEqual(response.status_code, 409)
        self.assertIn("ATLAS_AI_ENABLED=1", response.json()["detail"])

    def test_real_worker_executes_a_job_through_the_actual_api(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        endpoint = f"http://127.0.0.1:{port}"
        worker = ComputeWorker(endpoint, self.agent, http_timeout=1)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(endpoint + "/api/v1/health", timeout=0.3) as response:
                        if response.status == 200:
                            break
                except Exception:
                    time.sleep(0.05)
            else:
                self.fail("server did not start")
            created = self.client.post(
                "/api/v1/jobs",
                json={
                    "name": "integration", "runtime": "python",
                    "script": "print('api-worker-output')\nresult = 'api-worker-result'\n",
                    "memory_mb": 128, "timeout_seconds": 5,
                },
                headers=self.auth(),
            )
            self.assertEqual(created.status_code, 201, created.text)
            job_id = created.json()["id"]
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                worker.poll()
                job = self.client.get(f"/api/v1/jobs/{job_id}", headers=self.auth()).json()
                if job["status"] == "completed":
                    break
                self.assertNotEqual(job["status"], "failed", job["log"])
                time.sleep(0.02)
            else:
                self.fail(f"worker did not finish: {worker.last_error}; job={job}")
            self.assertEqual(job["worker"], "pi-iota")
            self.assertEqual(job["result"], "api-worker-result")
            self.assertIn("api-worker-output", job["log"])
        finally:
            worker.close()
            server.should_exit = True
            thread.join(timeout=3)

    def test_sdk_talks_to_a_real_listener(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        health = f"http://127.0.0.1:{port}/api/v1/health"
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(health, timeout=0.3) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.05)
        else:
            self.fail("server did not start")
        client = Client(f"http://127.0.0.1:{port}", self.token())
        job = client.submit("sdk", "print(1)\n", {"memory": "128Mi", "timeout_seconds": 5})
        self.assertEqual(job["status"], "queued")
        with self.assertRaises(AtlasError):
            client.wait(job["id"], timeout=1)
        self.assertEqual(client.cancel(job["id"])["status"], "cancelled")
        self.assertEqual(client.workers()["workers"], [])
        server.should_exit = True
        thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
