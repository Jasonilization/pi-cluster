"""Explicitly enabled, single-job ATLAS compute worker.

Integration with the node agent is intentionally left to the caller: only the
pi-iota agent should instantiate this class, and only when
ATLAS_COMPUTE_ENABLE=1. ``poll`` never waits for a job to finish, so the caller
can continue publishing telemetry between polls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import urllib.parse
import urllib.request


MAX_OUTPUT_BYTES = 64 * 1024
MAX_RESULT_BYTES = 16 * 1024
_MAX_RESPONSE_BYTES = 1_000_000
_MAX_SCRIPT_CHARACTERS = 32_768
_OUTPUT_TRUNCATED = "\n[combined stdout/stderr truncated]\n"


@dataclass
class _RunningJob:
    job: dict[str, Any]
    process: subprocess.Popen
    directory: tempfile.TemporaryDirectory
    result_path: str
    deadline: float
    output: bytearray = field(default_factory=bytearray)
    output_truncated: bool = False
    output_lock: threading.Lock = field(default_factory=threading.Lock)
    reader_stop: threading.Event = field(default_factory=threading.Event)
    reader: threading.Thread | None = None
    reap_deadline: float | None = None
    timed_out: bool = False
    aborted: bool = False


def _decode_bounded(raw: bytes, limit: int) -> str:
    text = raw.decode("utf-8", "replace")
    encoded = text.encode("utf-8")
    if len(encoded) > limit:
        text = encoded[:limit].decode("utf-8", "ignore")
    return text


def _bounded_log(raw: bytes, truncated: bool, note: str | None = None) -> str:
    suffix = (_OUTPUT_TRUNCATED if truncated else "") + (f"\n{note}" if note else "")
    suffix_bytes = suffix.encode("utf-8")
    prefix_limit = max(0, MAX_OUTPUT_BYTES - len(suffix_bytes))
    return _decode_bounded(raw[:prefix_limit], prefix_limit) + suffix


def _validate_job(job: Any) -> dict[str, Any]:
    if not isinstance(job, dict):
        raise ValueError("Control plane returned a job that is not an object")
    job_id = job.get("id")
    name = job.get("name")
    runtime = job.get("runtime")
    script = job.get("script")
    memory_mb = job.get("memory_mb")
    timeout_seconds = job.get("timeout_seconds")
    if not isinstance(job_id, str) or not 1 <= len(job_id) <= 128:
        raise ValueError("Control plane returned an invalid job id")
    if not isinstance(name, str) or not 1 <= len(name) <= 80:
        raise ValueError("Control plane returned an invalid job name")
    if runtime != "python":
        raise ValueError("Only the python job runtime is accepted")
    if not isinstance(script, str) or not 1 <= len(script) <= _MAX_SCRIPT_CHARACTERS:
        raise ValueError("Control plane returned an invalid job script")
    if isinstance(memory_mb, bool) or not isinstance(memory_mb, int) or not 64 <= memory_mb <= 512:
        raise ValueError("Control plane returned an invalid memory limit")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, int)
        or not 1 <= timeout_seconds <= 120
    ):
        raise ValueError("Control plane returned an invalid timeout")
    return {
        "id": job_id,
        "name": name,
        "runtime": runtime,
        "script": script,
        "memory_mb": memory_mb,
        "timeout_seconds": timeout_seconds,
    }


class ComputeWorker:
    """Claim and execute at most one real local Python subprocess at a time."""

    def __init__(
        self,
        endpoint: str,
        token: str,
        *,
        python_executable: str | None = None,
        http_timeout: float = 10.0,
        monotonic: Any = time.monotonic,
    ) -> None:
        parsed = urllib.parse.urlsplit(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("A valid ATLAS HTTP endpoint is required")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Credentials are not allowed in the ATLAS endpoint URL")
        if not isinstance(token, str) or not token:
            raise ValueError("A scoped agent token is required")
        if not 0 < http_timeout <= 30:
            raise ValueError("The HTTP timeout must be between 0 and 30 seconds")
        self.endpoint = endpoint.rstrip("/")
        self._token = token
        self._python = python_executable or sys.executable
        self._wrapper = str(Path(__file__).with_name("worker_child.py").resolve())
        self._http_timeout = http_timeout
        self._monotonic = monotonic
        self._running: _RunningJob | None = None
        self._pending_completion: dict[str, Any] | None = None
        self._closed = False
        self.last_error: str | None = None

    @property
    def busy(self) -> bool:
        return self._running is not None

    @property
    def active_job_id(self) -> str | None:
        return self._running.job["id"] if self._running is not None else None

    def _safe_error(self, exc: BaseException) -> str:
        text = str(exc).replace(self._token, "[redacted]")
        return f"{type(exc).__name__}: {text}"[:300]

    def _request(self, request: urllib.request.Request) -> bytes:
        with urllib.request.urlopen(request, timeout=self._http_timeout) as response:
            status = response.getcode()
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
        if status != 200:
            raise RuntimeError("Control plane returned a non-200 response")
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise RuntimeError("Control-plane response exceeded the size limit")
        return raw

    def _claim(self) -> dict[str, Any] | None:
        request = urllib.request.Request(
            self.endpoint + "/api/v1/worker/jobs/claim",
            data=b"{}",
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        payload = json.loads(self._request(request))
        if not isinstance(payload, dict) or "job" not in payload:
            raise ValueError("Control plane returned an invalid claim response")
        return payload["job"]

    def _post_completion(self, completion: dict[str, Any]) -> None:
        job_id = urllib.parse.quote(completion["id"], safe="")
        body = json.dumps(
            {"status": completion["status"], "log": completion["log"], "result": completion["result"]},
            allow_nan=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint + f"/api/v1/worker/jobs/{job_id}/complete",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        self._request(request)

    def _drain_output(self, running: _RunningJob) -> None:
        stream = running.process.stdout
        if stream is None:
            return
        try:
            while not running.reader_stop.is_set():
                chunk = stream.read(8192)
                if not chunk:
                    break
                with running.output_lock:
                    available = MAX_OUTPUT_BYTES - len(running.output)
                    if available > 0:
                        running.output.extend(chunk[:available])
                    if len(chunk) > available:
                        running.output_truncated = True
        except (OSError, ValueError):
            # Closing the stream is how close() unblocks a reader left behind by
            # a descendant that inherited the output pipe.
            pass
        finally:
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    def _start(self, claimed: Any) -> None:
        job_id = claimed.get("id") if isinstance(claimed, dict) else None
        try:
            job = _validate_job(claimed)
        except (TypeError, ValueError) as exc:
            if isinstance(job_id, str) and 1 <= len(job_id) <= 128:
                self._pending_completion = {
                    "id": job_id,
                    "status": "failed",
                    "log": _bounded_log(b"", False, self._safe_error(exc)),
                    "result": None,
                }
            else:
                raise
            return

        directory = tempfile.TemporaryDirectory(prefix="atlas-compute-")
        script_path = os.path.join(directory.name, "job.py")
        result_path = os.path.join(directory.name, "result")
        try:
            with open(script_path, "w", encoding="utf-8") as script_file:
                script_file.write(job["script"])
            os.chmod(script_path, 0o600)
            command = [
                self._python,
                "-I",
                "-S",
                self._wrapper,
                script_path,
                result_path,
                str(job["memory_mb"] * 1024 * 1024),
                str(job["timeout_seconds"]),
            ]
            environment = {
                "HOME": directory.name,
                "TMPDIR": directory.name,
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            }
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=directory.name,
                env=environment,
                shell=False,
                start_new_session=True,
                bufsize=0,
            )
        except Exception as exc:
            directory.cleanup()
            self._pending_completion = {
                "id": job["id"],
                "status": "failed",
                "log": _bounded_log(b"", False, "Job startup failed: " + self._safe_error(exc)),
                "result": None,
            }
            return

        running = _RunningJob(
            job=job,
            process=process,
            directory=directory,
            result_path=result_path,
            deadline=self._monotonic() + job["timeout_seconds"],
        )
        running.reader = threading.Thread(
            target=self._drain_output,
            args=(running,),
            name=f"atlas-output-{job['id']}",
            daemon=True,
        )
        running.reader.start()
        self._running = running

    def _kill_session(self, running: _RunningJob) -> None:
        if hasattr(os, "killpg"):
            try:
                os.killpg(running.process.pid, signal.SIGKILL)
                return
            except (ProcessLookupError, PermissionError, OSError):
                pass
        if running.process.poll() is None:
            try:
                running.process.kill()
            except OSError:
                pass

    def _read_result(self, path: str) -> str | None:
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    return None
                with os.fdopen(descriptor, "rb", closefd=False) as result_file:
                    raw = result_file.read(MAX_RESULT_BYTES + 1)
            finally:
                os.close(descriptor)
        except (FileNotFoundError, OSError, ValueError):
            return None
        if len(raw) <= MAX_RESULT_BYTES:
            return _decode_bounded(raw, MAX_RESULT_BYTES)
        suffix = "\n[result truncated]\n"
        prefix_limit = MAX_RESULT_BYTES - len(suffix.encode("utf-8"))
        return _decode_bounded(raw[:prefix_limit], prefix_limit) + suffix

    def _finish(self, running: _RunningJob, returncode: int) -> None:
        with running.output_lock:
            output = bytes(running.output)
            truncated = running.output_truncated
        # The child has its own SIGALRM/SIGXCPU backstop that can fire at the
        # deadline before the parent's poll notices — classify those deaths as
        # timeouts too, or the log depends on a platform timing race.
        timeout_signals = {
            -signum
            for signum in (getattr(signal, "SIGALRM", None), getattr(signal, "SIGXCPU", None))
            if signum is not None
        }
        timed_out = running.timed_out or returncode in timeout_signals
        note = None
        if running.aborted:
            note = "Worker closed before the job finished."
        elif timed_out:
            note = f"Job exceeded its {running.job['timeout_seconds']}-second time limit."
        elif returncode != 0:
            note = f"Job exited with status {returncode}."
        succeeded = returncode == 0 and not timed_out and not running.aborted
        result = self._read_result(running.result_path) if succeeded else None
        self._pending_completion = {
            "id": running.job["id"],
            "status": "completed" if succeeded else "failed",
            "log": _bounded_log(output, truncated, note),
            "result": result,
        }
        self._running = None
        running.directory.cleanup()

    def _advance(self, running: _RunningJob) -> None:
        returncode = running.process.poll()
        if returncode is None:
            if self._monotonic() >= running.deadline:
                running.timed_out = True
                self._kill_session(running)
            return

        if self._monotonic() >= running.deadline:
            running.timed_out = True

        # Reap any descendants left in the job's private session, then allow the
        # reader to observe EOF without making poll() wait on the subprocess.
        self._kill_session(running)
        now = self._monotonic()
        if running.reap_deadline is None:
            running.reap_deadline = now + 0.2
        if running.reader is not None and running.reader.is_alive():
            if now < running.reap_deadline:
                return
            running.reader_stop.set()
            if running.process.stdout is not None:
                try:
                    running.process.stdout.close()
                except OSError:
                    pass
        self._finish(running, returncode)

    def poll(self) -> None:
        """Advance HTTP/process state without waiting for job completion."""
        if self._closed:
            return
        try:
            if self._pending_completion is not None:
                completion = self._pending_completion
                self._post_completion(completion)
                self._pending_completion = None
                self.last_error = None
                return
            if self._running is not None:
                self._advance(self._running)
                return
            claimed = self._claim()
            self.last_error = None
            if claimed is not None:
                self._start(claimed)
        except Exception as exc:
            # Network and malformed-response failures must not stop telemetry.
            # Response bodies are never included in this bounded error string.
            self.last_error = self._safe_error(exc)

    def close(self) -> None:
        """Stop any active session and make one bounded completion attempt."""
        if self._closed:
            return
        self._closed = True
        running = self._running
        if running is not None:
            running.aborted = True
            self._kill_session(running)
            try:
                returncode = running.process.wait(timeout=2)
            except (OSError, subprocess.SubprocessError):
                returncode = running.process.poll()
                if returncode is None:
                    returncode = -signal.SIGKILL
            if running.reader is not None:
                running.reader.join(timeout=0.2)
                if running.reader.is_alive():
                    running.reader_stop.set()
                    if running.process.stdout is not None:
                        try:
                            running.process.stdout.close()
                        except OSError:
                            pass
            try:
                self._finish(running, returncode)
            except Exception as exc:
                self.last_error = self._safe_error(exc)
                self._running = None
                running.directory.cleanup()
        if self._pending_completion is not None:
            try:
                self._post_completion(self._pending_completion)
            except Exception as exc:
                self.last_error = self._safe_error(exc)
            self._pending_completion = None
