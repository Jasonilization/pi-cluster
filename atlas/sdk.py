"""Small client for the compute API. It does not run a job locally."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request


class AtlasError(RuntimeError):
    pass


class Client:
    def __init__(self, endpoint: str, api_key: str):
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key

    def submit(self, name: str, script: str, resources: dict | None = None) -> dict:
        resources = resources or {}
        body = {
            "name": name,
            "runtime": "python",
            "script": script,
            "memory_mb": _memory(resources.get("memory", "256Mi")),
            "timeout_seconds": int(resources.get("timeout_seconds", 30)),
        }
        return self._request("POST", "/api/v1/jobs", body)

    def job(self, job_id: str) -> dict:
        return self._request("GET", f"/api/v1/jobs/{job_id}")

    def cancel(self, job_id: str) -> dict:
        return self._request("POST", f"/api/v1/jobs/{job_id}/cancel")

    def logs(self, job_id: str) -> dict:
        return self._request("GET", f"/api/v1/jobs/{job_id}/logs")

    def results(self, job_id: str) -> dict:
        return self._request("GET", f"/api/v1/jobs/{job_id}/results")

    def workers(self) -> dict:
        return self._request("GET", "/api/v1/workers")

    def wait(self, job_id: str, timeout: float = 30) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            current = self.job(job_id)
            if current["status"] in {"completed", "failed", "cancelled"}:
                return current
            time.sleep(0.5)
        raise AtlasError(f"{job_id} is still {self.job(job_id)['status']}")

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.endpoint + path,
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise AtlasError(f"{exc.code} {detail}") from exc


def _memory(value: str | int) -> int:
    if isinstance(value, int):
        return value
    text = value.strip().lower()
    if text.endswith("mi"):
        return int(text[:-2])
    if text.endswith("mb"):
        return int(text[:-2])
    return int(text)
