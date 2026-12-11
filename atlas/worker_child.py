"""Resource-limited child entry point for an ATLAS Python job.

This module is executed directly with ``python -I -S``. The parent supplies a
script and a result path inside a private temporary directory. A job can expose
an optional result by assigning a string (or None) to a top-level ``result``
variable. Its stdout and stderr are inherited as one combined, bounded stream
by the parent.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
import runpy
import signal
import sys

try:
    import resource
except ImportError:  # Windows: no POSIX rlimits; parent still enforces wall time.
    resource = None  # type: ignore[assignment]


MAX_OUTPUT_BYTES = 64 * 1024
MAX_RESULT_BYTES = 16 * 1024
_RESULT_TRUNCATED = "\n[result truncated]\n"


def _limited_result(value: str) -> bytes:
    raw = value.encode("utf-8", "replace")
    if len(raw) <= MAX_RESULT_BYTES:
        return raw
    suffix = _RESULT_TRUNCATED.encode("utf-8")
    prefix = raw[: MAX_RESULT_BYTES - len(suffix)].decode("utf-8", "ignore").encode("utf-8")
    return prefix + suffix


def _set_limits(memory_bytes: int, timeout_seconds: int) -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise RuntimeError("ATLAS compute jobs must run as an unprivileged user")

    os.umask(0o077)
    if resource is None:
        print(
            "POSIX resource limits are unavailable on this host; Linux is required for enforcement.",
            file=sys.stderr,
            flush=True,
        )
        return
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT_BYTES, MAX_OUTPUT_BYTES))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    else:
        # macOS can reject every finite address-space rlimit after the
        # interpreter has started. Do not claim memory isolation there.
        print(
            "Memory address-space rlimit is unavailable on this host; Linux is required for memory enforcement.",
            file=sys.stderr,
            flush=True,
        )
    cpu_seconds = max(1, int(math.ceil(timeout_seconds)))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    # The parent enforces the same wall deadline and kills the whole session.
    # This timer is a backstop if the parent itself stops unexpectedly.
    if hasattr(signal, "setitimer"):
        signal.setitimer(signal.ITIMER_REAL, float(timeout_seconds))


def main() -> None:
    if len(sys.argv) != 5:
        raise SystemExit("usage: worker_child.py SCRIPT RESULT MEMORY_BYTES TIMEOUT_SECONDS")
    script = str(Path(sys.argv[1]).resolve())
    result_path = str(Path(sys.argv[2]).resolve())
    memory_bytes = int(sys.argv[3])
    timeout_seconds = int(sys.argv[4])
    if memory_bytes < 1 or not 1 <= timeout_seconds <= 120:
        raise SystemExit("invalid child resource limits")

    _set_limits(memory_bytes, timeout_seconds)
    namespace = runpy.run_path(script, run_name="__main__")
    value = namespace.get("result")
    if value is None:
        return
    if not isinstance(value, str):
        raise TypeError("The top-level job result must be a string or None")
    with open(result_path, "wb") as result_file:
        result_file.write(_limited_result(value))


if __name__ == "__main__":
    main()
