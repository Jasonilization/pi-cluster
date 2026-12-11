"""Hardware-free checks for the real local ATLAS compute subprocess worker."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time
import unittest
from unittest import mock

from atlas.compute_agent import ComputeWorker, MAX_OUTPUT_BYTES, MAX_RESULT_BYTES


_TEST_TOKEN = "loopback-test-agent-token"


class _ControlPlane:
    def __init__(self) -> None:
        self.jobs: list[dict | None] = []
        self.claims: list[dict] = []
        self.completions: list[dict] = []
        self.lock = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        state = self.server.state
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        authorization = self.headers.get("Authorization")
        if authorization != f"Bearer {_TEST_TOKEN}":
            self._reply(401, {"error": "bad token"})
            return
        if self.path == "/api/v1/worker/jobs/claim":
            with state.lock:
                job = state.jobs.pop(0) if state.jobs else None
                state.claims.append({"body": body, "authorization": authorization})
            self._reply(200, {"job": job})
            return
        if self.path.startswith("/api/v1/worker/jobs/") and self.path.endswith("/complete"):
            job_id = self.path[len("/api/v1/worker/jobs/") : -len("/complete")]
            with state.lock:
                state.completions.append(
                    {"id": job_id, "body": body, "authorization": authorization}
                )
            self._reply(200, {"ok": True})
            return
        self._reply(404, {"error": "not found"})

    def _reply(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _job(name: str, script: str, timeout_seconds: int = 5) -> dict:
    return {
        "id": name,
        "name": name,
        "runtime": "python",
        "script": script,
        "memory_mb": 128,
        "timeout_seconds": timeout_seconds,
    }


class ComputeAgentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.state = _ControlPlane()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.state = self.state
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"
        self.workers: list[ComputeWorker] = []

    def tearDown(self) -> None:
        for worker in self.workers:
            worker.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def worker(self) -> ComputeWorker:
        worker = ComputeWorker(self.endpoint, _TEST_TOKEN, http_timeout=1)
        self.workers.append(worker)
        return worker

    def wait_for_completion(self, worker: ComputeWorker, count: int = 1) -> dict:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            with self.state.lock:
                if len(self.state.completions) >= count:
                    return self.state.completions[count - 1]
            worker.poll()
            time.sleep(0.01)
        self.fail(f"job did not complete; worker error: {worker.last_error}")

    def test_real_subprocess_success_and_scoped_http_contract(self) -> None:
        self.state.jobs.append(
            _job(
                "success",
                "import os\n"
                "import time\n"
                "from pathlib import Path\n"
                "print('answer', 6 * 7, flush=True)\n"
                "print('credential', os.environ.get('ATLAS_TEST_CREDENTIAL', 'absent'), flush=True)\n"
                "print('private-cwd', Path.cwd().name.startswith('atlas-compute-'), flush=True)\n"
                "time.sleep(0.2)\n"
                "result = 'real local result'\n",
            )
        )
        with mock.patch.dict(os.environ, {"ATLAS_TEST_CREDENTIAL": "not-a-real-credential"}):
            worker = self.worker()
            worker.poll()
            self.assertTrue(worker.busy)
            self.assertEqual(worker.active_job_id, "success")
            # These polls do not wait for the sleeping child or claim more work.
            for _ in range(3):
                worker.poll()
            with self.state.lock:
                self.assertEqual(len(self.state.claims), 1)
            completion = self.wait_for_completion(worker)

        self.assertEqual(completion["id"], "success")
        self.assertEqual(completion["authorization"], f"Bearer {_TEST_TOKEN}")
        body = completion["body"]
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["result"], "real local result")
        self.assertIn("answer 42", body["log"])
        self.assertIn("credential absent", body["log"])
        self.assertIn("private-cwd True", body["log"])
        self.assertNotIn("not-a-real-credential", body["log"])
        self.assertFalse(worker.busy)
        with self.state.lock:
            self.assertEqual(self.state.claims[0]["body"], {})
            self.assertEqual(len(self.state.claims), 1)

    def test_nonzero_script_is_failed_with_combined_output(self) -> None:
        self.state.jobs.append(
            _job(
                "failure",
                "import sys\n"
                "print('stdout-before-error')\n"
                "print('stderr-before-error', file=sys.stderr)\n"
                "result = 'must not be returned'\n"
                "raise ValueError('intentional local failure')\n",
            )
        )
        worker = self.worker()
        worker.poll()
        body = self.wait_for_completion(worker)["body"]
        self.assertEqual(body["status"], "failed")
        self.assertIsNone(body["result"])
        self.assertIn("stdout-before-error", body["log"])
        self.assertIn("stderr-before-error", body["log"])
        self.assertIn("ValueError: intentional local failure", body["log"])
        self.assertIn("Job exited with status", body["log"])

    def test_combined_output_and_result_are_bounded(self) -> None:
        self.state.jobs.append(
            _job(
                "bounded",
                "import sys\n"
                "for index in range(2500):\n"
                "    sys.stdout.write('o' * 64)\n"
                "    sys.stderr.write('e' * 64)\n"
                "result = 'r' * 20000\n",
            )
        )
        worker = self.worker()
        worker.poll()
        body = self.wait_for_completion(worker)["body"]
        self.assertEqual(body["status"], "completed")
        self.assertLessEqual(len(body["log"].encode("utf-8")), MAX_OUTPUT_BYTES)
        self.assertIn("[combined stdout/stderr truncated]", body["log"])
        self.assertLessEqual(len(body["result"].encode("utf-8")), MAX_RESULT_BYTES)
        self.assertTrue(body["result"].endswith("[result truncated]\n"))

    def test_wall_timeout_fails_real_subprocess(self) -> None:
        self.state.jobs.append(_job("timeout", "import time\ntime.sleep(30)\n", timeout_seconds=1))
        worker = self.worker()
        started = time.monotonic()
        worker.poll()
        body = self.wait_for_completion(worker)["body"]
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(body["status"], "failed")
        self.assertIsNone(body["result"])
        self.assertIn("exceeded its 1-second time limit", body["log"])


if __name__ == "__main__":
    unittest.main()
